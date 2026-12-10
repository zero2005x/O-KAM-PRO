#!/usr/bin/env python3
"""Reconstruct the Hi3861L MCU command dispatcher from the RAM alias.

This is a static, read-only analysis.  It does not execute the MCU image, does
not contact a device, and does not treat an absent xref as proof of absence.

The important correction over the 2026-10-24 acceptance parser is that the
descriptor table starts four bytes *before* 0x4a0934:

    flash 0x4a0930 -> RAM 0xdfe90   entry = {u32 index; u32 name_ptr; u32 handler_ptr}

The dispatcher's own constant is 0xdfe90, its loop stride is 12, and the byte
it passes to the handler as a0 is entry+0, i.e. the index.  The older
{name_ptr,handler_ptr,mcu_id} view at 0x4a0934 is the same bytes with a
one-field shift; the apparent "mcu_id = index+1" is the next entry's index.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import hi3861l_isa as isa  # noqa: E402

CODE = HERE / "analysis/hi3861_code.bin"
ENCODER = HERE / "rootfs_extract/usr/bin/encoder"
OUT_JSON = HERE / "dispatcher_evidence.json"
OUT_ASM = HERE / "dispatcher_disassembly.asm"
CODE_SHA256 = "e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7"
ENCODER_SHA256 = "023518f571e323a16fe5d773e26e09866b4eed43f4fb0c1618d3283582ff57c5"
BASE = 0x40D3C0
IMAGE_SIZE = 613008

# startup / copy4 evidence (independently re-derived below from hi3861l_memmap)
COPY4_SRC = 0x4A0900
COPY4_DST = 0x0DFE60
COPY4_SIZE = 0x0E60

TABLE_RAM = 0x0DFE90
TABLE_FLASH = 0x4A0930
ENTRY_SIZE = 12
ENTRY_COUNT = 62
TABLE_END_RAM = TABLE_RAM + ENTRY_SIZE * ENTRY_COUNT
TABLE_END_FLASH = TABLE_FLASH + ENTRY_SIZE * ENTRY_COUNT

LEGACY_TABLE_FLASH = 0x4A0934
LEGACY_TABLE_END = 0x4A0C1C

DISPATCHER_ENTRY = 0x41C93E
DISPATCHER_BODY = 0x41C942
DISPATCHER_END = 0x41CA6E

HOST_TABLE_FILE = 0x4BA0BC
HOST_TABLE_STRIDE = 45
HOST_TABLE_COUNT = 61

TABLE_492000_IMAGE = 0x84C40
TABLE_492000_RUNTIME = 0x492000
TABLE_492000_COUNT = 67


def sha(blob: bytes) -> str:
    return isa.sha256_bytes(blob)


def s32(v: int) -> int:
    return v - 0x100000000 if v & 0x80000000 else v


def host_names(enc: bytes) -> list[dict]:
    out = []
    for i in range(HOST_TABLE_COUNT):
        off = HOST_TABLE_FILE + i * HOST_TABLE_STRIDE
        raw = enc[off:off + HOST_TABLE_STRIDE]
        name = raw.split(b"\x00", 1)[0].decode("ascii", "replace")
        out.append({
            "index": i,
            "name": name,
            "file_offset": f"0x{off:x}",
            "vaddr": f"0x{0x8CA0BC + i * HOST_TABLE_STRIDE:x}",
        })
    return out


def startup_model(code: bytes) -> dict:
    """Re-run the existing startup trace and expose copy4 as evidence."""
    import hi3861l_memmap as mm
    t = mm.trace(code, BASE)
    copies = {c["label"]: c for c in t["data_copies"]}
    bss = t["bss_clears"]
    copy4 = copies["copy4"]
    assert copy4["src"] == COPY4_SRC, copy4
    assert copy4["dest"] == COPY4_DST, copy4
    assert copy4["size"] == COPY4_SIZE, copy4
    table_src = copy4["src"] + (TABLE_RAM - copy4["dest"])
    assert table_src == TABLE_FLASH, hex(table_src)
    assert TABLE_END_RAM <= copy4["dest"] + copy4["size"]
    return {
        "base": f"0x{BASE:08x}",
        "gp": f"0x{t['gp']:08x}" if t["gp"] is not None else None,
        "sp": f"0x{t['sp']:08x}" if t["sp"] is not None else None,
        "mtvec": f"0x{t['mtvec']:08x}" if t["mtvec"] is not None else None,
        "copy4": {
            "source_runtime": f"0x{copy4['src']:08x}",
            "dest_runtime": f"0x{copy4['dest']:08x}",
            "size": copy4["size"],
            "end_runtime": f"0x{copy4['dest'] + copy4['size']:08x}",
            "iterations": copy4["iterations"],
            "provenance": "hi3861l_memmap.trace: startup lw/sw loop at image 0x4e258..0x4e268",
        },
        "descriptor": {
            "source_runtime": f"0x{table_src:08x}",
            "ram_runtime": f"0x{TABLE_RAM:08x}",
            "source_to_ram_delta": f"0x{TABLE_RAM - table_src:x}",
            "table_end_ram": f"0x{TABLE_END_RAM:08x}",
            "table_end_flash": f"0x{TABLE_END_FLASH:08x}",
            "inside_copy4": TABLE_RAM >= copy4["dest"] and TABLE_END_RAM <= copy4["dest"] + copy4["size"],
        },
        "bss_clears": bss,
        "sparse_ram_segments": [
            {"range": [f"0x{copy4['dest']:08x}", f"0x{copy4['dest'] + copy4['size']:08x}"],
             "source": f"image 0x{copy4['src'] - BASE:08x}", "kind": "copy4"},
            {"range": [f"0x{TABLE_RAM:08x}", f"0x{TABLE_END_RAM:08x}"],
             "source": f"image 0x{TABLE_FLASH - BASE:08x}", "kind": "descriptor table alias"},
        ],
        "note": "Static alias only. No RAM dump was read; pointer fields remain flash-absolute runtime addresses.",
    }


def parse_table(code: bytes, names: list[dict]) -> list[dict]:
    out = []
    for i in range(ENTRY_COUNT):
        off = TABLE_FLASH - BASE + i * ENTRY_SIZE
        index, name_ptr, handler_ptr = struct.unpack_from("<III", code, off)
        noff = name_ptr - BASE if BASE <= name_ptr < BASE + len(code) else None
        name = None
        if noff is not None:
            end = code.find(b"\x00", noff)
            if end >= 0:
                name = code[noff:end].decode("ascii", "replace")
        handler_image = handler_ptr - BASE if BASE <= handler_ptr < BASE + len(code) else None
        host = names[i]["name"] if i < len(names) else None
        out.append({
            "index": i,
            "index_field": index,
            "index_field_matches": index == i,
            "flash_offset": f"0x{TABLE_FLASH + i * ENTRY_SIZE:08x}",
            "ram_offset": f"0x{TABLE_RAM + i * ENTRY_SIZE:08x}",
            "name_ptr": f"0x{name_ptr:08x}",
            "handler_ptr": f"0x{handler_ptr:08x}",
            "handler_image_offset": (f"0x{handler_image:x}" if handler_image is not None else None),
            "name": name,
            "host_name": host,
            "name_matches_host": (name == host) if host is not None else None,
            "handler_is_null": handler_ptr == 0,
            "bytes": code[off:off + ENTRY_SIZE].hex(),
        })
    # every first word must be the index; the last entry is followed by padding
    assert all(e["index_field_matches"] for e in out)
    assert out[61]["name"] == "cmd_unknown_func"
    assert out[61]["handler_ptr"] == "0x00000000"
    return out


def legacy_view(code: bytes, names: list[dict]) -> dict:
    """Document the old {name,handler,next-index} reading as an off-by-4 view."""
    entries = []
    for i in range(ENTRY_COUNT):
        off = LEGACY_TABLE_FLASH - BASE + i * ENTRY_SIZE
        name_ptr, handler_ptr, field2 = struct.unpack_from("<III", code, off)
        noff = name_ptr - BASE if BASE <= name_ptr < BASE + len(code) else None
        name = None
        if noff is not None:
            end = code.find(b"\x00", noff)
            if end >= 0:
                name = code[noff:end].decode("ascii", "replace")
        entries.append({
            "index": i,
            "name_ptr": f"0x{name_ptr:08x}",
            "handler_ptr": f"0x{handler_ptr:08x}",
            "field2": field2,
            "name": name,
        })
    return {
        "range": f"0x{LEGACY_TABLE_FLASH:x}..0x{LEGACY_TABLE_END:x}",
        "entries": entries,
        "explanation": (
            "This range begins one u32 late.  Its 'mcu_id' column is the next "
            "record's index field; the final 'id=0' is the four zero bytes at "
            "0x4a0c18, outside the real table.  The real table is "
            "0x4a0930..0x4a0c18."
        ),
    }


def find_jal_xrefs(code: bytes, target: int) -> list[dict]:
    out = []
    for o in range(0, len(code) - 3):
        w = struct.unpack_from("<I", code, o)[0]
        if (w & 0x7F) != 0x6F:
            continue
        imm = (((w >> 31) & 1) << 20) | (((w >> 21) & 0x3FF) << 1) | \
              (((w >> 20) & 1) << 11) | (((w >> 12) & 0xFF) << 12)
        if imm & (1 << 20):
            imm -= 1 << 21
        if BASE + o + imm == target:
            out.append({"site_runtime": f"0x{BASE + o:08x}", "site_image": f"0x{o:x}",
                        "target": f"0x{target:08x}", "kind": "jal"})
    return out


def handler_reference_audit(code: bytes, table: list[dict]) -> dict:
    """Find direct/absolute users of the three handler entries.

    This is deliberately a narrow audit: direct JAL, l.li absolute immediate,
    and aligned raw u32.  It does not claim whole-program xref completeness.
    """
    targets = {24: 0x41BE02, 20: 0x41BC8E, 31: 0x41BE8C}
    out = {}
    for idx, target in targets.items():
        jal = find_jal_xrefs(code, target)
        lli = []
        for o in range(0, len(code) - 5):
            w = int.from_bytes(code[o:o + 6], "little")
            if (w & 0x7F) == 0x1F and ((w >> 12) & 0xF) == 0 and ((w >> 16) & 0xFFFFFFFF) == target:
                lli.append(f"0x{BASE + o:08x}")
        raw = []
        for o in range(0, len(code) - 3, 2):
            if struct.unpack_from("<I", code, o)[0] == target:
                raw.append(f"0x{BASE + o:08x}")
        raw_values = [int(x, 16) for x in raw]
        out[str(idx)] = {
            "handler_ptr": f"0x{target:08x}",
            "direct_jal_sites": jal,
            "absolute_lli_sites": lli,
            "raw_u32_sites": raw,
            "descriptor_handler_field": f"0x{int(table[idx]['flash_offset'], 16) + 8:08x}",
            "conclusion": "No matching direct JAL/l.li pattern; only the descriptor field matches a halfword-aligned raw u32 search. Other addressing modes, indirect users and unscanned memory remain open.",
        }
        assert not jal and not lli
        assert raw_values == [int(table[idx]["flash_offset"], 16) + 8]
    return out


def table_492000(code: bytes) -> dict:
    entries = []
    for i in range(TABLE_492000_COUNT):
        p = struct.unpack_from("<I", code, TABLE_492000_IMAGE + 4 * i)[0]
        entries.append({"index": i, "value": f"0x{p:08x}",
                        "image_offset": f"0x{p - BASE:x}" if BASE <= p < BASE + len(code) else None})
    values = [e["value"] for e in entries]
    # direct absolute references (l.li and raw words) to the table range
    refs = []
    for o in range(0, len(code) - 5):
        w = int.from_bytes(code[o:o + 6], "little")
        if (w & 0x7F) == 0x1F and ((w >> 12) & 0xF) == 0:
            imm = (w >> 16) & 0xFFFFFFFF
            if TABLE_492000_RUNTIME <= imm < TABLE_492000_RUNTIME + 4 * TABLE_492000_COUNT:
                refs.append({"kind": "l.li", "site": f"0x{BASE + o:08x}", "value": f"0x{imm:08x}"})
    for o in range(0, len(code) - 3, 2):
        w = struct.unpack_from("<I", code, o)[0]
        if TABLE_492000_RUNTIME <= w < TABLE_492000_RUNTIME + 4 * TABLE_492000_COUNT:
            refs.append({"kind": "raw32", "site": f"0x{BASE + o:08x}", "value": f"0x{w:08x}"})
    return {
        "runtime": f"0x{TABLE_492000_RUNTIME:08x}",
        "image_offset": f"0x{TABLE_492000_IMAGE:x}",
        "count": TABLE_492000_COUNT,
        "entries": entries,
        "unique_targets": len(set(values)),
        "direct_absolute_references": refs,
        "conclusion": (
            "Not the command table.  Every entry is a code-space pointer, many "
            "are duplicated, and the dispatcher uses 0xdfe90.  Its actual "
            "purpose is not proven; no l.li/raw absolute reference was found."
        ),
    }


def public_insn(ins: dict) -> dict:
    """Drop decoder-internal fields from an instruction record."""
    return {k: v for k, v in ins.items() if not k.startswith("_") and k != "written_regs"}


def key_instruction(insns: list[dict], addr: int) -> dict:
    for x in insns:
        if x["addr"] == addr:
            return public_insn(x)
    raise KeyError(hex(addr))


def dispatcher_analysis(code: bytes, table: list[dict], names: list[dict]) -> dict:
    insns = isa.disassemble(code, DISPATCHER_ENTRY - BASE, DISPATCHER_END - BASE, BASE)
    assert not any(x["unknown"] for x in insns), "unexpected undecoded dispatcher instruction"
    blocks = isa.split_basic_blocks(insns, DISPATCHER_ENTRY, DISPATCHER_END)
    by_addr = {x["addr"]: x for x in insns}
    for b in blocks:
        body = [by_addr[a] for a in b["instructions"]]
        b["start_hex"] = f"0x{b['start']:08x}"
        b["end_hex"] = f"0x{b['end']:08x}"
        b["successors_hex"] = [f"0x{x:08x}" for x in b["successors"]]
        b["bytes_hex"] = "".join(x["bytes"] for x in body)
        b["instructions_detail"] = [
            {"addr": f"0x{x['addr']:08x}", "bytes": x["bytes"], "text": x["text"],
             "unknown": x["unknown"]}
            for x in body
        ]
        term = body[-1]
        b["terminator"] = term["text"]
        b["terminator_bytes"] = term["bytes"]
        b["branch_condition"] = (
            term["text"] if (term["mnemonic"].startswith("b") or term["mnemonic"] in
                             ("c.beqz", "c.bnez", "c.j", "c.jal", "j", "jal", "jalr", "c.jr", "c.jalr", "ret"))
            else None
        )
        b["unknown_count"] = sum(1 for x in body if x["unknown"])

    key_addrs = {
        "table_base": 0x41C942,
        "loop_count": 0x41C950,
        "loop_name_load": 0x41C954,
        "length_like_call": 0x41C958,
        "compare_like_call": 0x41C966,
        "match_branch": 0x41C96A,
        "stride": 0x41C96E,
        "loop_branch": 0x41C970,
        "default_index": 0x41C974,
        "handler_load_check": 0x41C980,
        "null_branch": 0x41C982,
        "args_len_sub": 0x41C9C8,
        "args_ptr_add": 0x41C9D2,
        "handler_load_call": 0x41CA0E,
        "a0_load_call": 0x41CA12,
        "indirect_call": 0x41CA16,
    }
    keys = {k: key_instruction(insns, a) for k, a in key_addrs.items()}

    expected = {
        0x41C950: "addi s5, zero, 0x3e", 0x41C954: "lw a0, 4(s2)",
        0x41C96A: "c.beqz a0, 0xe", 0x41C96E: "c.addi s2, 0xc",
        0x41C980: "c.lw a5, 8(a5)", 0x41C982: "c.bnez a5, 0x46",
        0x41CA0E: "lw a5, 8(s2)", 0x41CA12: "lbu a0, 0(s2)",
        0x41CA16: "c.jalr a5",
    }
    for addr, text in expected.items():
        if by_addr[addr]["text"] != text:
            raise ValueError(f"dispatcher instruction mismatch at {addr:#x}")

    # l.li table base: s2 = 0x0dfe90
    lli = [x for x in insns if x.get("kind") == "lli" and x["imm"] == TABLE_RAM]
    assert len(lli) == 1, lli

    # Sanity: entry 24 / 20 / 31 are the named handlers.
    by_index = {e["index"]: e for e in table}
    assert by_index[24]["handler_image_offset"] == "0xea42"
    assert by_index[20]["handler_image_offset"] == "0xe8ce"
    assert by_index[31]["handler_image_offset"] == "0xeacc"

    nulls = [e["index"] for e in table if e["handler_is_null"]]
    index38 = by_index[38]
    host38 = next(n for n in names if n["index"] == 38)["name"]
    mcu38 = index38["name"]
    # first differing byte between host and MCU names
    first_diff = None
    for i, (a, b) in enumerate(zip(host38, mcu38)):
        if a != b:
            first_diff = {"offset": i, "host_byte": f"0x{ord(a):02x}",
                          "host_char": a, "mcu_byte": f"0x{ord(b):02x}",
                          "mcu_char": b}
            break
    compare_len = len(mcu38)
    compare_prefix = mcu38[:compare_len]
    host_prefix = host38[:compare_len]

    model = {
        "entry": 24,
        "input": "cmd_get_wifi_version",
        "table_base": f"0x{TABLE_RAM:08x}",
        "entry_addr": f"0x{TABLE_RAM + 24 * ENTRY_SIZE:08x}",
        "index_byte": by_index[24]["index_field"],
        "name_ptr": by_index[24]["name_ptr"],
        "handler_ptr": by_index[24]["handler_ptr"],
        "handler_image_offset": by_index[24]["handler_image_offset"],
        "a0_at_handler": by_index[24]["index_field"],
        "a1_at_handler": 0,
        "a2_at_handler": 0,
        "assumptions": [
            "the first 12-byte record whose name matches is entry 24",
            "the bounded compare returns zero for exact equality",
            "the handler is called through c.jalr a5 with a0=entry+0",
        ],
    }

    # A small, explicit model of the loop for the version query.  This is a
    # data-flow model, not execution.
    def model_lookup(input_name: str) -> dict:
        data = input_name.encode("ascii")
        for e in table:
            if e["name"] is None:
                continue
            n = e["name"].encode("ascii")
            if len(data) < len(n):
                continue
            if data[:len(n)] == n:
                if e["handler_is_null"]:
                    return {"matched_index": e["index"], "path": "null_handler",
                            "a0": e["index_field"], "called": False}
                args = data[len(n):]
                return {"matched_index": e["index"], "path": "call",
                        "a0": e["index_field"], "a1": "input+{}".format(len(n)) if args else 0,
                        "a2": len(args), "handler": e["handler_ptr"], "called": True,
                        "args_hex": args.hex()}
        return {"matched_index": 61, "path": "default_null", "a0": 61, "called": False}

    model_24 = model_lookup("cmd_get_wifi_version")
    assert model_24["matched_index"] == 24 and model_24["a0"] == 24

    # index38 host name / MCU name comparison
    index38_model = {
        "host_name": host38,
        "mcu_name": mcu38,
        "host_len": len(host38),
        "mcu_len": len(mcu38),
        "compare_len_used_by_parser": compare_len,
        "first_difference": first_diff,
        "host_prefix": host_prefix,
        "mcu_prefix": compare_prefix,
        "prefix_equal": host_prefix == compare_prefix,
        "match_if_strict_strcmp": host38 == mcu38,
        "match_if_bounded_prefix_compare": host_prefix == compare_prefix,
        "handler_is_null": index38["handler_is_null"],
        "model_assumptions": ["ROM name helpers act as length/bounded bytewise compare", "compiler co-routines and intervening calls preserve callee-saved registers"],
        "host_name_lookup": model_lookup(host38),
        "mcu_name_lookup": model_lookup(mcu38),
        "conclusion": (
            "No bytewise comparison can match at offset 8 (host 'l' vs MCU '_'); "
            "the bounded compare length is the MCU name length.  Even if it "
            "matched, handler_ptr is 0 and the generic null branch returns "
            "without an indirect call."
        ),
    }
    assert index38_model["host_name_lookup"]["path"] == "default_null"
    assert index38_model["mcu_name_lookup"]["path"] == "null_handler"

    dataflow = [
        {"step": 1, "addr": "0x41c942", "text": f"l.li s2, 0x{TABLE_RAM:08x}",
         "effect": "s2 = RAM descriptor table base (flash source 0x4a0930)"},
        {"step": 2, "addr": "0x41c950", "text": "addi s5, zero, 0x3e",
         "effect": "loop bound = 62 entries"},
        {"step": 3, "addr": "0x41c954", "text": "lw a0, 4(s2)",
         "effect": "a0 = entry.name_ptr (offset +4)"},
        {"step": 4, "addr": "0x41c958", "text": "jal 0x3fb72e",
         "effect": "length-like call; returns name length in a0 (inferred)"},
        {"step": 5, "addr": "0x41c966", "text": "jal 0x3fb74c",
         "effect": "bounded compare-like call(input, name, length); zero means match"},
        {"step": 6, "addr": "0x41c970", "text": "bne s0, s5, -0x1c",
         "effect": "next record: s2 += 12, index++"},
        {"step": 7, "addr": "0x41c9c8", "text": "sub s7, s6, s3",
         "effect": "args_len = input_len - name_len"},
        {"step": 8, "addr": "0x41c9d2", "text": "add s5, s4, s3",
         "effect": "args_ptr = input + name_len, or 0 when no args"},
        {"step": 9, "addr": "0x41ca0e", "text": "lw a5, 8(s2)",
         "effect": "a5 = entry.handler_ptr (offset +8)"},
        {"step": 10, "addr": "0x41ca12", "text": "lbu a0, 0(s2)",
         "effect": "a0 = zero-extended entry.index (offset +0), NOT an mcu_id"},
        {"step": 11, "addr": "0x41ca16", "text": "c.jalr a5",
         "effect": "indirect call handler(a0=index, a1=args_ptr, a2=args_len)"},
    ]

    return {
        "function": {
            "name": "app_hi_channel_handler_cmd",
            "name_evidence": "log string 0x493158 used at 0x41c9aa with line 0x62c",
            "entry_runtime": f"0x{DISPATCHER_ENTRY:08x}",
            "body_runtime": f"0x{DISPATCHER_BODY:08x}",
            "end_runtime": f"0x{DISPATCHER_END:08x}",
            "entry_image_offset": f"0x{DISPATCHER_ENTRY - BASE:x}",
            "callers": find_jal_xrefs(code, DISPATCHER_ENTRY),
        },
        "table_base_instruction": lli[0],
        "loop": {
            "count": 62,
            "stride": 12,
            "count_instruction": keys["loop_count"],
            "stride_instruction": keys["stride"],
            "loop_branch": keys["loop_branch"],
        },
        "name_compare": {
            "length_call": keys["length_like_call"],
            "compare_call": keys["compare_like_call"],
            "targets": {"length_like": "0x3fb72e", "compare_like": "0x3fb74c"},
            "semantics": (
                "The first call's result is used as the compare length and to "
                "advance past the name.  The second call returns zero on a "
                "match.  Exact libc identity is not proven because both targets "
                "are ROM addresses outside the code slice."
            ),
        },
        "handler_call": {
            "null_check_load": keys["handler_load_check"],
            "null_branch": keys["null_branch"],
            "handler_load": keys["handler_load_call"],
            "a0_load": keys["a0_load_call"],
            "indirect_call": keys["indirect_call"],
            "a0_source": "entry+0 (u8 index field)",
            "a1_source": "input + name_len, or 0 when input_len == name_len",
            "a2_source": "input_len - name_len",
        },
        "blocks": blocks,
        "dataflow": dataflow,
        "model_version_entry24": model_24,
        "null_handlers": [{"index": e["index"], "name": e["name"],
                           "handler_ptr": e["handler_ptr"]} for e in table if e["handler_is_null"]],
        "index38": index38_model,
        "instructions": [public_insn(x) for x in insns],
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--code", default=str(CODE))
    ap.add_argument("--encoder", default=str(ENCODER))
    ap.add_argument("--json", default=str(OUT_JSON))
    ap.add_argument("--asm", default=str(OUT_ASM))
    ap.add_argument("--force-check-failure", action="store_true")
    args = ap.parse_args(argv)

    code = Path(args.code).read_bytes()
    enc = Path(args.encoder).read_bytes()
    checks = {
        "code_sha256": sha(code) == CODE_SHA256,
        "encoder_sha256": sha(enc) == ENCODER_SHA256,
        "image_size": len(code) == IMAGE_SIZE,
    }
    if not all(checks.values()):
        print(json.dumps({"checks": checks, "error": "input identity mismatch"}, indent=2))
        return 2

    names = host_names(enc)
    startup = startup_model(code)
    table = parse_table(code, names)
    legacy = legacy_view(code, names)
    d = dispatcher_analysis(code, table, names)
    hrefs = handler_reference_audit(code, table)
    t492 = table_492000(code)

    # Corrected table must fit inside copy4 and end four bytes before the old
    # inclusive end; the old range includes zero padding.
    checks.update({
        "table_has_62_entries": len(table) == 62,
        "table_base_is_0xdfe90": d["table_base_instruction"]["imm"] == TABLE_RAM,
        "table_in_copy4": startup["descriptor"]["inside_copy4"],
        "table_end_0x4a0c18": TABLE_END_FLASH == 0x4A0C18,
        "index_field_equals_index": all(e["index_field"] == e["index"] for e in table),
        "entry24_index_24": table[24]["index_field"] == 24,
        "entry24_handler_ea42": table[24]["handler_image_offset"] == "0xea42",
        "entry20_handler_e8ce": table[20]["handler_image_offset"] == "0xe8ce",
        "entry31_handler_eacc": table[31]["handler_image_offset"] == "0xeacc",
        "null_handlers_6_plus_sentinel": [e["index"] for e in table if e["handler_is_null"]] == [21, 25, 38, 39, 40, 43, 61],
        "index38_name_diff": d["index38"]["first_difference"] is not None,
        "only_index38_name_diff": [e["index"] for e in table[:61] if not e["name_matches_host"]] == [38],
        "index38_host_default_null": d["index38"]["host_name_lookup"]["path"] == "default_null",
        "index38_mcu_null_handler": d["index38"]["mcu_name_lookup"]["path"] == "null_handler",
        "dispatcher_no_unknown": not any(x["unknown"] for x in d["instructions"]),
        "a0_is_entry_index": d["handler_call"]["a0_source"] == "entry+0 (u8 index field)",
        "handler_jalr_present": d["handler_call"]["indirect_call"]["mnemonic"] == "c.jalr",
        "version_model_a0_24": d["model_version_entry24"]["a0"] == 24,
        "legacy_is_shifted_by_4": LEGACY_TABLE_FLASH - TABLE_FLASH == 4,
        "table_492000_not_dispatcher": d["table_base_instruction"]["imm"] != TABLE_492000_RUNTIME,
        "table_492000_direct_refs": len(t492["direct_absolute_references"]) == 0,
        "handlers_no_direct_jal": all(not v["direct_jal_sites"] for v in hrefs.values()),
        "handlers_only_descriptor_raw": all(len(v["raw_u32_sites"]) == 1 for v in hrefs.values()),
        "inputs_unchanged": sha(code) == CODE_SHA256 and sha(enc) == ENCODER_SHA256,
    })
    if args.force_check_failure:
        checks["forced_failure"] = False

    evidence = {
        "schema": "okam.hi3861l.dispatcher_evidence.v1",
        "inputs": {
            "code": {"path": str(Path(args.code)), "size": len(code), "sha256": sha(code)},
            "encoder": {"path": str(Path(args.encoder)), "size": len(enc), "sha256": sha(enc)},
        },
        "coordinates": {
            "load_base": f"0x{BASE:08x}",
            "image_to_runtime": "runtime = 0x40d3c0 + image_offset",
            "image_to_body": "body = image + 0x140",
            "image_to_nested": "nested = image + 0x3c0",
            "ram": "0x000d8000..0x0011e000 (public Hi3861 map; no RAM dump)",
            "flash": "0x400000.. mapped SPI flash; descriptor source is flash-absolute",
        },
        "startup_model": startup,
        "table": {
            "layout": "{u32 index; u32 name_ptr; u32 handler_ptr} (little-endian)",
            "entry_size": ENTRY_SIZE,
            "count": ENTRY_COUNT,
            "flash_start": f"0x{TABLE_FLASH:08x}",
            "flash_end_exclusive": f"0x{TABLE_END_FLASH:08x}",
            "ram_start": f"0x{TABLE_RAM:08x}",
            "ram_end_exclusive": f"0x{TABLE_END_RAM:08x}",
            "entries": table,
            "legacy_view": legacy,
            "correction": (
                "The prompt/acceptance range [0x4a0934,0x4a0c1c) is shifted by "
                "one u32.  The dispatcher uses 0xdfe90, whose flash source is "
                "0x4a0930; fields are index/name/handler, not name/handler/mcu_id."
            ),
        },
        "dispatcher": d,
        "handler_reference_audit": hrefs,
        "table_0x492000": t492,
        "checks": checks,
        "helper_assumptions": ["ROM length/compare helpers follow the inferred ABI and bytewise semantics", "Save/restore co-routines and intervening calls preserve callee-saved state"],
        "coverage": {
            "dispatcher": "linear decode of the target function; counts computed from dispatcher.instructions/blocks",
            "table": "62/62 entries decoded from bytes",
            "a0": "static data-flow from entry+0 to c.jalr; no runtime execution",
        },
        "limitations": [
            "No RAM dump: table alias is a deterministic startup-copy model, not a read of live RAM.",
            "No MCU execution or SDIO trace: a0/a1/a2 at the handler are static data-flow, not runtime observed.",
            "ROM helpers 0x3fb72e/0x3fb74c are outside the code slice; their exact libc identity is inferred from argument/return use.",
            "The handler call is proven at the instruction level; the handler's internal behavior is separate evidence.",
            "0x492000's purpose remains unknown; only its non-use as this command table is shown.",
        ],
    }
    Path(args.json).write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Minimal human-readable disassembly with key annotations.
    ann = {
        0x41C942: "table base = RAM alias of flash 0x4a0930",
        0x41C950: "62 entries",
        0x41C954: "name_ptr = entry+4",
        0x41C958: "name length helper (ROM)",
        0x41C966: "bounded compare helper (ROM); zero = match",
        0x41C970: "stride 12 loop",
        0x41C980: "handler_ptr = entry+8",
        0x41C982: "null handler branch",
        0x41C9C8: "args_len = input_len - name_len",
        0x41C9D2: "args_ptr = input + name_len",
        0x41CA0E: "handler load",
        0x41CA12: "a0 = entry index byte",
        0x41CA16: "indirect handler call",
    }
    lines = [
        f"# Hi3861L dispatcher disassembly (static); code sha256 {CODE_SHA256}",
        f"# load base 0x{BASE:08x}; image->runtime add 0x{BASE:x}",
        f"# table RAM 0x{TABLE_RAM:08x} <- flash 0x{TABLE_FLASH:08x}; entry 12 bytes",
        f"# function app_hi_channel_handler_cmd entry 0x{DISPATCHER_ENTRY:08x}",
        "",
    ]
    for x in d["instructions"]:
        note = ann.get(x["addr"])
        line = f'{x["addr"]:08x}  {x["bytes"]:12s}  {x["text"]}'
        if note:
            line += f"    ; {note}"
        lines.append(line)
    Path(args.asm).write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"code sha256: {sha(code)}")
    print(f"table: {len(table)} entries, flash 0x{TABLE_FLASH:x}..0x{TABLE_END_FLASH:x}, "
          f"RAM 0x{TABLE_RAM:x}..0x{TABLE_END_RAM:x}")
    print(f"dispatcher: {len(d['instructions'])} instructions, "
          f"{len(d['blocks'])} blocks, unknown={sum(1 for x in d['instructions'] if x['unknown'])}")
    print(f"caller(s): {[c['site_runtime'] for c in d['function']['callers']]}")
    print(f"entry24: index={table[24]['index_field']} handler={table[24]['handler_ptr']} "
          f"image={table[24]['handler_image_offset']}")
    print(f"index38: host={d['index38']['host_name']!r} mcu={d['index38']['mcu_name']!r} "
          f"first_diff={d['index38']['first_difference']}")
    print(f"null handlers: {[e['index'] for e in table if e['handler_is_null']]}")
    print(f"checks: {json.dumps(checks, sort_keys=True)}")
    print(f"json: {args.json}")
    print(f"asm:  {args.asm}")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
