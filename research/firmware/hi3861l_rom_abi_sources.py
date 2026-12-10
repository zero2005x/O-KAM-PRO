#!/usr/bin/env python3
"""Read-only ROM ABI source-matrix builder.

Sources are pinned public OpenHarmony/HiSilicon files under
research/firmware/rom_abi_sources/openharmony-v3.2-beta1.  The tool parses
ELF32 relocatable objects, C headers, the target code slice and the reviewed
target evidence JSON.  It never executes target code or contacts a device.

The matrix separates:
  verified  - exact target body/field/register match to the pinned source
  candidate - API/prototype/callsite match, but no target ROM bytes/map
  rejected  - source prototype contradicts target callsite
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import hi3861l_isa as isa  # noqa: E402
import hi3861l_send_object as send  # noqa: E402
import hi3861l_callback_paths as cp
import hi3861l_submit_completion as sc  # noqa: E402

CODE = HERE / "analysis/hi3861_code.bin"
SRC = HERE / "rom_abi_sources/openharmony-v3.2-beta1"
MANIFEST = SRC / "source_manifest.json"
TARGET_EV = HERE / "submit_completion_evidence.json"
OUT = HERE / "rom_abi_source_matrix.json"
CODE_SHA = send.CODE_SHA
BASE = send.BASE

PINNED_COMMIT = "18aff8b7b1cad5023cc1b5ef09096dccf82b80c5"
PINNED_TAG = "OpenHarmony-v3.2-Beta1"
PINNED_FILES = {'include/hi_sdio_device.h': '020b1fa8628d1cb1ef851bcb89b3808c8dbc11279aa37454b3847b24f26aa7bd', 'driver/sdio_device.h': '605d6f92981da3492d169b2417a9b2113a3e6b09cc206c8252f5fdcb1972a0a6', 'objects/libsdio.a': 'f6a9800765c14ffcf94795846be97e0411c37824c3db105d53d1ce3801f1b779', 'objects/libbsp_base.o': '62df2ac63be1ea647ee28b4b99ee38e51e08b455c8ebc14d9e3991640456a565', 'license/LICENSE': '44cc4fba7215094a5052e369e00957932040fb636568b2d4ee61a93c3ff1d0ee', 'license/NOTICE': '75d60bbaa7d9797f7a416a9675e6e5e097eb77a759765277e6776fca2db5c108'}


VERSION_COMPARISON = [
    {"tag": "OpenHarmony-v3.2-Beta1", "commit": "18aff8b7b1cad5023cc1b5ef09096dccf82b80c5",
     "hi_sdio_device.h": "020b1fa8628d1cb1ef851bcb89b3808c8dbc11279aa37454b3847b24f26aa7bd",
     "sdio_device.h": "605d6f92981da3492d169b2417a9b2113a3e6b09cc206c8252f5fdcb1972a0a6",
     "libsdio.a": "f6a9800765c14ffcf94795846be97e0411c37824c3db105d53d1ce3801f1b779",
     "libbsp_base.o": "62df2ac63be1ea647ee28b4b99ee38e51e08b455c8ebc14d9e3991640456a565"},
    {"tag": "OpenHarmony-v3.2-Release", "commit": "8d277d5cf33d0704e1bed9fa547c469be473b7d9",
     "hi_sdio_device.h": "020b1fa8628d1cb1ef851bcb89b3808c8dbc11279aa37454b3847b24f26aa7bd",
     "sdio_device.h": "605d6f92981da3492d169b2417a9b2113a3e6b09cc206c8252f5fdcb1972a0a6",
     "libsdio.a": "f6a9800765c14ffcf94795846be97e0411c37824c3db105d53d1ce3801f1b779",
     "libbsp_base.o": "62df2ac63be1ea647ee28b4b99ee38e51e08b455c8ebc14d9e3991640456a565"},
    {"tag": "OpenHarmony-v5.0.0-Release", "commit": "e7706d5d1b33f03c676164f501edc452828c8f68",
     "hi_sdio_device.h": "020b1fa8628d1cb1ef851bcb89b3808c8dbc11279aa37454b3847b24f26aa7bd",
     "sdio_device.h": "605d6f92981da3492d169b2417a9b2113a3e6b09cc206c8252f5fdcb1972a0a6",
     "libsdio.a": "f6a9800765c14ffcf94795846be97e0411c37824c3db105d53d1ce3801f1b779",
     "libbsp_base.o": "62df2ac63be1ea647ee28b4b99ee38e51e08b455c8ebc14d9e3991640456a565"},
]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------- ELF32 / ar parsers ----------------

def parse_elf32(data: bytes) -> dict:
    if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1:
        raise ValueError("not ELF32 little-endian")
    (e_shoff,) = struct.unpack_from("<I", data, 32)
    (e_shentsize, e_shnum, e_shstrndx) = struct.unpack_from("<HHH", data, 46)
    if e_shentsize != 40 or e_shoff == 0:
        raise ValueError("bad ELF section table")
    raw = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        raw.append(struct.unpack_from("<IIIIIIIIII", data, off))
    shstr_off, shstr_size = raw[e_shstrndx][4], raw[e_shstrndx][5]
    shstr = data[shstr_off:shstr_off + shstr_size]

    def name_at(no):
        end = shstr.find(b"\0", no)
        return shstr[no:end].decode("utf-8", "replace")

    sections = []
    for i, (name, typ, flags, addr, off, size, link, info, align, entsize) in enumerate(raw):
        sections.append({"index": i, "name": name_at(name), "type": typ, "offset": off,
                         "size": size, "link": link, "info": info, "entsize": entsize,
                         "bytes": data[off:off + size]})
    symtab = next((s for s in sections if s["type"] == 2), None)
    if symtab is None:
        raise ValueError("no .symtab")
    strtab = sections[symtab["link"]] if symtab["link"] < len(sections) else None
    strings = strtab["bytes"] if strtab else b""
    symbols = []
    for off in range(0, symtab["size"], 16):
        name, value, size, info, other, shndx = struct.unpack_from("<IIIBBH", symtab["bytes"], off)
        end = strings.find(b"\0", name)
        symbols.append({"name": strings[name:end].decode("utf-8", "replace"),
                        "value": value, "size": size, "info": info, "shndx": shndx})
    relocs = []
    for s in sections:
        if s["type"] != 4:
            continue
        for off in range(0, s["size"], 12):
            r_off, r_info, r_add = struct.unpack_from("<IIi", s["bytes"], off)
            sym = r_info >> 8
            typ = r_info & 0xff
            relocs.append({"section": s["name"], "offset": r_off, "type": typ,
                           "sym": sym, "addend": r_add,
                           "sym_name": symbols[sym]["name"] if sym < len(symbols) else ""})
    return {"sections": sections, "symbols": symbols, "relocs": relocs}


def extract_ar_member(data: bytes, wanted: str) -> bytes:
    if data[:8] != b"!<arch>\n":
        raise ValueError("not ar archive")
    off = 8
    longnames = b""
    while off + 60 <= len(data):
        hdr = data[off:off + 60]
        raw_name = hdr[:16].decode("ascii", "replace").strip()
        try:
            size = int(hdr[48:58].decode("ascii").strip())
        except ValueError:
            raise ValueError("bad ar member size")
        body = data[off + 60:off + 60 + size]
        if raw_name == "//":
            longnames = body
        name = raw_name
        if raw_name.startswith("/") and raw_name[1:].isdigit():
            no = int(raw_name[1:])
            end = longnames.find(b"/\n", no)
            if end < 0:
                end = longnames.find(b"\n", no)
            name = longnames[no:end].decode("ascii", "replace").rstrip("/")
        elif name.endswith("/"):
            name = name[:-1]
        if name == wanted:
            return body
        off += 60 + size + (size & 1)
    raise ValueError(f"archive member not found: {wanted}")


def section_for_symbol(obj: dict, symbol_name: str) -> dict:
    sym = next((s for s in obj["symbols"] if s["name"] == symbol_name and s["size"]), None)
    if sym is None:
        raise ValueError(f"missing symbol: {symbol_name}")
    if sym["shndx"] == 0 or sym["shndx"] >= len(obj["sections"]):
        raise ValueError(f"symbol has no section: {symbol_name}")
    sec = obj["sections"][sym["shndx"]]
    return {"symbol": sym, "section": sec, "bytes": sec["bytes"][sym["value"]:sym["value"] + sym["size"]]}


def relocs_for_section(obj: dict, section_name: str) -> list[dict]:
    return [r for r in obj["relocs"] if r["section"] == ".rela" + section_name]


# ---------------- header parser ----------------

def strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def parse_defines(text: str) -> dict:
    out = {}
    for m in re.finditer(r"^\s*#define\s+(\w+)\s+(0x[0-9a-fA-F]+|[0-9]+)\b", text, re.M):
        out[m.group(1)] = int(m.group(2), 0)
    return out


def parse_struct(text: str, typedef_name: str) -> str:
    end = text.find("} " + typedef_name)
    if end < 0:
        end = text.find("}" + typedef_name)
    if end < 0:
        raise ValueError(f"struct not found: {typedef_name}")
    start = text.rfind("typedef struct", 0, end)
    if start < 0:
        raise ValueError(f"typedef not found: {typedef_name}")
    brace = text.find("{", start, end)
    if brace < 0:
        raise ValueError(f"struct brace not found: {typedef_name}")
    return text[brace + 1:end]


def parse_simple_fields(body: str, defines: dict) -> list[dict]:
    body = strip_comments(body)
    fields = []
    for line in body.split(";"):
        line = " ".join(line.split())
        if not line:
            continue
        m = re.match(r"(hi_u32|hi_u16|hi_u8|hi_s8|hi_s32|uintptr_t)\s+(\w+)(?:\[(\w+)\])?$", line)
        if not m:
            raise ValueError(f"unsupported struct field: {line}")
        typ, name, arr = m.groups()
        count = 1
        if arr:
            count = int(arr) if arr.isdigit() else defines.get(arr)
            if count is None:
                raise ValueError(f"unknown array constant: {arr}")
        sizes = {"hi_u32": 4, "hi_s32": 4, "uintptr_t": 4, "hi_u16": 2, "hi_u8": 1, "hi_s8": 1}
        fields.append({"type": typ, "name": name, "count": count,
                       "elem_size": sizes[typ], "size": sizes[typ] * count})
    return fields


def layout_fields(fields: list[dict]) -> dict:
    off = 0
    layout = {}
    for f in fields:
        align = f.get("elem_size", min(f["size"], 4))
        off = (off + align - 1) & ~(align - 1)
        layout[f["name"]] = {"offset": off, "size": f["size"], "type": f["type"]}
        off += f["size"]
    return {"fields": layout, "size": (off + 3) & ~3}


def parse_callback_fields(body: str) -> list[dict]:
    body = strip_comments(body)
    out = []
    for m in re.finditer(r"(hi_s32|hi_void)\s*\(\s*\*\s*(\w+)\s*\)\s*\(([^)]*)\)\s*;", body):
        ret, name, args = m.groups()
        args = [a.strip() for a in args.split(",") if a.strip() and a.strip() != "hi_void"]
        out.append({"return": ret, "name": name, "args": args, "arity": len(args)})
    return out


def parse_prototypes(text: str) -> dict:
    text = strip_comments(text)
    out = {}
    for m in re.finditer(r"^\s*([A-Za-z_]\w*\s*\*?)\s*(hi_sdio_\w+)\s*\(([^;]*)\)\s*;", text, re.M):
        ret, name, args = m.groups()
        args = [a.strip() for a in args.split(",") if a.strip() and a.strip() != "hi_void"]
        out[name] = {"return": " ".join(ret.split()), "args": args, "arity": len(args)}
    return out


# ---------------- target/SDK semantics ----------------

def numeric_operand(text: str) -> int | None:
    nums = re.findall(r"(-?(?:0x[0-9a-fA-F]+|[0-9]+))", text)
    if not nums:
        return None
    return int(nums[-1], 0)


def semantics(insns: list[dict], limit_const: int = 0x10000) -> dict:
    offs, consts = set(), set()
    for i in insns:
        t = i.get("text", "")
        for m in re.finditer(r"(-?(?:0x[0-9a-fA-F]+|[0-9]+))\([^)]*\)", t):
            offs.add(int(m.group(1), 0))
        if any(t.startswith(x + " ") for x in ("li", "addi", "andi", "lui", "ori", "slli", "srli")) or t.startswith("l.li "):
            v = numeric_operand(t)
            if v is not None and (abs(v) <= limit_const or v == 0x80001280):
                consts.add(v)
            if v is not None and 0x40340000 <= v < 0x40340200:
                offs.add(v - 0x40340000)
    return {"memory_offsets": sorted(offs), "small_constants": sorted(consts)}


def target_facts(code: bytes, ev: dict) -> dict:
    target = sc.get_insn if hasattr(sc, "get_insn") else send.get_insn
    # 0x490e20..0x490eac
    ins = []
    a = 0x490E20
    while a < 0x490EAC:
        i = send.get_insn(code, a)
        ins.append(i)
        a += i["length"]
    sem = semantics(ins)
    return {
        "code_sha256": sha256(code),
        "write_extendinfo": {"range": ["0x490e20", "0x490eac"],
                             "instructions": len(ins), **sem,
                             "sites": ev["sites"]},
        "callback_slots": [hex(x) for x in cp.table(code, 1)["callbacks"]],
        "callback_slots_second": [hex(x) for x in cp.table(code, 2)["callbacks"]],
        "registers": {"0x4034013c": "SDIO_FUN1_CREDIT_INFO_BASE",
                      "0x40340140": "SDIO_FUN1_EXTEND_REG_BASE"},
        "descriptor_offsets": {"total": 0x08, "pointer": 0x0C, "flag": 0x10,
                               "comm_reg": 0x11, "commreg_isvalid": 0x51,
                               "valid_commreg_cnt": 0x54},
    }


def source_facts(src: Path) -> dict:
    manifest = json.loads((src / "source_manifest.json").read_text())
    if manifest["source"]["commit"] != PINNED_COMMIT or manifest["source"]["tag"] != PINNED_TAG:
        raise ValueError("source manifest commit/tag mismatch")
    declared = {f["path"]: f["sha256"] for f in manifest["files"]}
    if declared != PINNED_FILES or len(manifest["files"]) != len(PINNED_FILES):
        raise ValueError("source manifest pinned file inventory/hash mismatch")
    for f in manifest["files"]:
        p = src / f["path"]
        got = sha256(p.read_bytes())
        if got != f["sha256"]:
            raise ValueError(f"source hash mismatch: {f['path']}")
    htext = (src / "include/hi_sdio_device.h").read_text()
    dtext = (src / "driver/sdio_device.h").read_text()
    defines = parse_defines(htext + "\n" + dtext)
    ext = layout_fields(parse_simple_fields(parse_struct(htext, "hi_sdio_extendfunc"), defines))
    cbs = parse_callback_fields(parse_struct(htext, "hi_sdio_intcallback"))
    protos = parse_prototypes(htext)
    adma = layout_fields(parse_simple_fields(parse_struct(htext, "hi_sdio_admatable"), defines))
    return {"manifest": manifest, "defines": defines, "extendfunc": ext,
            "callbacks": cbs, "prototypes": protos, "admatable": adma}


def sdk_function(src: Path, archive_member: str | None, archive: str | None,
                 obj_path: str | None, symbol: str) -> dict:
    data = (src / (obj_path or "")).read_bytes() if obj_path else (src / archive).read_bytes()
    if archive_member:
        data = extract_ar_member(data, archive_member)
    obj = parse_elf32(data)
    got = section_for_symbol(obj, symbol)
    ins = list(isa.disassemble(got["bytes"], 0, len(got["bytes"]), 0))
    return {"symbol": symbol, "section": got["section"]["name"],
            "size": len(got["bytes"]), "relocs": relocs_for_section(obj, got["section"]["name"]),
            "semantics": semantics(ins), "instructions": len(ins),
            "sha256": sha256(got["bytes"]),
            "instruction_evidence": [{"offset": i["addr"], "bytes": i["bytes"], "text": i["text"]} for i in ins]}


def sdk_globals(obj_path: Path) -> dict:
    obj = parse_elf32(obj_path.read_bytes())
    wanted = ("g_admatable", "g_chan_callback", "g_extend_func_info", "g_sdio_info")
    return {s["name"]: {"size": s["size"], "section_index": s["shndx"]}
            for s in obj["symbols"] if s["name"] in wanted}


def validate_candidate_map(candidate: dict, expected: dict) -> None:
    for addr, api in expected.items():
        if candidate.get(addr) != api:
            raise ValueError(f"candidate map mismatch: {addr}: {candidate.get(addr)!r} != {api!r}")


def build_matrix(code: bytes | None = None, target_ev: dict | None = None,
                 allow_mutated_target: bool = False) -> dict:
    code = CODE.read_bytes() if code is None else code
    if target_ev is None:
        target_ev = json.loads(TARGET_EV.read_text())
    if sha256(code) != CODE_SHA and not allow_mutated_target:
        raise ValueError("target code SHA mismatch")
    source = source_facts(SRC)
    target = target_facts(code, target_ev)

    sdk_write = sdk_function(SRC, "sdio_slave_flash.o", "objects/libsdio.a", None,
                             "hi_sdio_write_extendinfo")
    sdk_reg = sdk_function(SRC, None, None, "objects/libbsp_base.o",
                           "hi_sdio_register_callback")
    sdk_set = sdk_function(SRC, None, None, "objects/libbsp_base.o",
                           "hi_sdio_set_admatable")
    sdk_complete = sdk_function(SRC, None, None, "objects/libbsp_base.o",
                                "hi_sdio_complete_send")
    sdk_pad = sdk_function(SRC, None, None, "objects/libbsp_base.o",
                           "hi_sdio_set_pad_admatab")
    sdk_send = sdk_function(SRC, None, None, "objects/libbsp_base.o",
                            "hi_sdio_send_data")
    sdk_get = sdk_function(SRC, None, None, "objects/libbsp_base.o",
                           "hi_sdio_get_extend_info")
    sdk_padding = sdk_function(SRC, None, None, "objects/libbsp_base.o",
                               "hi_sdio_padding_xfercnt")
    globals_ = sdk_globals(SRC / "objects/libbsp_base.o")

    # The write_extendinfo body is the strongest source-to-target match.
    target_offsets = set(target["write_extendinfo"]["memory_offsets"])
    sdk_offsets = set(sdk_write["semantics"]["memory_offsets"])
    common_offsets = sorted(target_offsets & sdk_offsets)
    # Narrow, explicit instruction anchors: this is a reviewed fingerprint, not a
    # general equivalence prover. Preserve register roles and branch destinations.
    target_patterns = {
        0x490E26: "c.lw s1, 0x54(a0)", 0x490E28: "addi a4, zero, 0x40",
        0x490E32: "blt a4, s1, 0x4a", 0x490E36: "c.mv a2, a0",
        0x490E3A: "addi a3, zero, 0x58", 0x490E3E: "addi a1, zero, 0x58",
        0x490E42: "l.li a0, 0x0011b5a0", 0x490E48: "jal -0x95626",
        0x490E4E: "c.bnez a0, 0x2e", 0x490E50: "c.lw a5, 8(s0)",
        0x490E54: "l.li a4, 0x0011b800", 0x490E5A: "c.sw a5, 0x30(a4)",
        0x490E5C: "lb a4, 0x10(s0)", 0x490E62: "bne a4, a5, 0xe",
        0x490E66: "c.lw a4, 0xc(s0)", 0x490E68: "l.li a5, 0x4034013c",
        0x490E6E: "c.sw a4, 0(a5)", 0x490E70: "lb a4, 0x51(s0)",
        0x490E76: "beq a4, a5, 0x22", 0x490E86: "lw a2, 0x11(a3)",
        0x490E90: "c.sw a2, 0(a3)", 0x490E92: "bge s1, a5, -0x10",
        0x490E9A: "l.li a4, 0x40340140",
    }
    target_anchor_evidence = [{"address": hex(a), "expected": t,
                              "actual": send.get_insn(code, a)["text"],
                              "matches": send.get_insn(code, a)["text"] == t}
                             for a, t in target_patterns.items()]
    sdk_relocs = {(r["offset"], r["sym_name"]) for r in sdk_write["relocs"] if r["type"] != 51}
    sdk_link_match = {(0x18, "g_extend_func_info"), (0x24, "g_extend_func_info"),
                      (0x28, "memcpy_s"), (0x38, "g_sdio_info"), (0x3c, "g_sdio_info")} <= sdk_relocs
    sdk_body_match = sdk_write["sha256"] == "687b7e16bebd4527d45e4bf15f690f884b42f91b2aeca3973a3d1de7c11dc0d3"
    body_match = all(x["matches"] for x in target_anchor_evidence) and sdk_link_match and sdk_body_match


    # Target descriptor fields from the target function/evidence.
    desc = target["descriptor_offsets"]
    ext_fields = source["extendfunc"]["fields"]
    desc_match = (ext_fields["xfer_count"]["offset"] == desc["total"] and
                  ext_fields["credit_info"]["offset"] == desc["pointer"] and
                  ext_fields["credit_isvalid"]["offset"] == desc["flag"] and
                  ext_fields["comm_reg"]["offset"] == desc["comm_reg"] and
                  ext_fields["commreg_isvalid"]["offset"] == desc["commreg_isvalid"] and
                  ext_fields["valid_commreg_cnt"]["offset"] == desc["valid_commreg_cnt"] and
                  source["extendfunc"]["size"] == 0x58)

    cb_names = [x["name"] for x in source["callbacks"]]
    expected_cb = ["rdstart_callback", "rdover_callback", "rderr_callback",
                   "wrstart_callback", "wrover_callback", "processmsg_callback",
                   "soft_rst_callback"]
    callback_match = (cb_names == expected_cb and len(source["callbacks"]) == 7 and
                      target["callback_slots"] == target["callback_slots_second"] and
                      target["callback_slots"] == ["0x48d5b2", "0x48d296", "0x48d20c", "0x48d7e0", "0x48d946", "0x48db96", "0x48d21e"])

    register_match = (source["defines"].get("SDIO_FUN1_CREDIT_INFO_BASE") == 0x13C and
                      source["defines"].get("SDIO_FUN1_EXTEND_REG_BASE") == 0x140 and
                      source["defines"].get("HI_SDIO_BASE_ADDR") == 0x40340000)

    # Prototype arity vs reviewed target call sites.
    proto_arity = {k: v["arity"] for k, v in source["prototypes"].items()}
    expected_arity = {"hi_sdio_register_callback": 1, "hi_sdio_write_extendinfo": 1,
                      "hi_sdio_set_admatable": 4, "hi_sdio_complete_send": 2,
                      "hi_sdio_set_pad_admatab": 3, "hi_sdio_send_data": 1,
                      "hi_sdio_get_extend_info": 0}
    arity_match = all(proto_arity.get(k) == v for k, v in expected_arity.items())
    reg_offsets = set(sdk_reg["semantics"]["memory_offsets"])
    register_body_match = all(x in reg_offsets for x in (0x0, 0x4, 0x8, 0xC, 0x10, 0x14, 0x18))

    callback_bindings = [
        {"slot": 0, "target": "0x48d5b2", "source": "rdstart_callback", "arity": 2, "target_arg_use": "a1 admatable; a0 len ignored", "status": "ABI-shape"},
        {"slot": 1, "target": "0x48d296", "source": "rdover_callback", "arity": 0, "target_arg_use": "no args; completion/free", "status": "ABI-shape"},
        {"slot": 2, "target": "0x48d20c", "source": "rderr_callback", "arity": 0, "target_arg_use": "no args; log", "status": "ABI-shape"},
        {"slot": 3, "target": "0x48d7e0", "source": "wrstart_callback", "arity": 2, "target_arg_use": "a0 len, a1 admatable", "status": "ABI-shape"},
        {"slot": 4, "target": "0x48d946", "source": "wrover_callback", "arity": 0, "target_arg_use": "no args; counter/status", "status": "ABI-shape"},
        {"slot": 5, "target": "0x48db96", "source": "processmsg_callback", "arity": 1, "target_arg_use": "a0 msg/status bits", "status": "ABI-shape"},
        {"slot": 6, "target": "0x48d21e", "source": "soft_rst_callback", "arity": 0, "target_arg_use": "no args; channel+0x1c", "status": "ABI-shape"},
    ]

    candidates = [
        {"address": "0x3f29de", "api": "hi_sdio_register_callback",
         "status": "candidate-strong", "basis": "target passes 7-entry callback table; SDK checks 7 nonnull pointers and copies into g_chan_callback"},
        {"address": "0x3f2b5e", "api": "hi_sdio_set_admatable",
         "status": "candidate-strong", "basis": "target callsite 4 args (dest,index,ptr,len); SDK prototype/body writes 8-byte ADMA entry"},
        {"address": "0x3f2b86", "api": "hi_sdio_complete_send",
         "status": "candidate", "basis": "target 2 args (admatable,index); SDK prototype 2 args"},
        {"address": "0x3f2b9c", "api": "hi_sdio_set_pad_admatab",
         "status": "candidate", "basis": "target 3 args (padlen,admatable,index); SDK prototype 3 args"},
        {"address": "0x3f2af0", "api": "hi_sdio_send_data",
         "status": "candidate", "basis": "target 1 arg total; SDK prototype hi_void hi_sdio_send_data(hi_u32)"},
        {"address": "0x3f3032", "api": "hi_sdio_get_extend_info",
         "status": "candidate", "basis": "target stores returned pointer, uses 0x58-byte descriptor; SDK returns hi_sdio_extendfunc*"},
        {"address": "0x490e20", "api": "hi_sdio_write_extendinfo",
         "status": "strong-body-match", "basis": "target body offsets/constants match pinned libsdio.a body; copy helper address identity remains unproven"},
    ]
    exclusions = []  # ABI exclusion retracted: pinned object's memcpy_s call sets a0..a3.
    candidates.extend([
        {"address": "0x3fb822", "api": "memcpy_s", "status": "candidate",
         "basis": "target and SDK write_extendinfo set a0..a3; SDK relocation +0x28 names memcpy_s; no target ROM map/body"},
        {"address": "0x3fb8e0", "api": "memset_s", "status": "unresolved",
         "basis": "four argument setup alone neither identifies nor excludes a secure-C variant; target ROM body missing"},
    ])


    checks = {
        "target_sha256": sha256(code) == CODE_SHA,
        "source_manifest_commit": source["manifest"]["source"]["commit"] == PINNED_COMMIT,
        "source_manifest_hashes": True,
        "write_extendinfo_offsets_common": all(x in target_offsets for x in sdk_offsets if x in (0x54, 0x8, 0x10, 0xC, 0x51, 0x11, 0x13C, 0x140)),
        "write_extendinfo_body_match": body_match,
        "extendfunc_layout_match": desc_match,
        "callback_struct_match": callback_match,
        "callback_register_body_match": register_body_match,
        "callback_bindings_count": [x["target"] for x in callback_bindings] == target["callback_slots"],
        "sdk_write_relocations_match": sdk_link_match,
        "sdk_write_body_fingerprint": sdk_body_match,
        "sdk_globals_present": all(k in globals_ for k in ("g_admatable", "g_chan_callback", "g_extend_func_info", "g_sdio_info")),
        "version_comparison_consistent": len(VERSION_COMPARISON) == 3 and all(
            x["hi_sdio_device.h"] == VERSION_COMPARISON[0]["hi_sdio_device.h"] and
            x["sdio_device.h"] == VERSION_COMPARISON[0]["sdio_device.h"] and
            x["libsdio.a"] == VERSION_COMPARISON[0]["libsdio.a"] and
            x["libbsp_base.o"] == VERSION_COMPARISON[0]["libbsp_base.o"] for x in VERSION_COMPARISON),
        "register_constants_match": register_match,
        "prototype_arity_match": arity_match,
        "admatable_size_8": source["admatable"]["size"] == 8,
        "padding_algorithm_present": sdk_padding["size"] > 0,
    }

    return {
        "schema": "okam.hi3861l.rom_abi_source_matrix.v2",
        "source": source["manifest"]["source"],
        "source_files": source["manifest"]["files"],
        "source_facts": {
            "extendfunc": source["extendfunc"],
            "callbacks": source["callbacks"],
            "callback_bindings": callback_bindings,
            "globals": globals_,
            "admatable": source["admatable"],
            "prototypes": source["prototypes"],
            "registers": {k: source["defines"].get(k) for k in
                          ("HI_SDIO_BASE_ADDR", "SDIO_FUN1_CREDIT_INFO_BASE", "SDIO_FUN1_EXTEND_REG_BASE")},
        },
        "sdk_globals": globals_,
        "callback_bindings": callback_bindings,
        "sdk_functions": {
            "hi_sdio_write_extendinfo": sdk_write,
            "hi_sdio_register_callback": sdk_reg,
            "hi_sdio_set_admatable": sdk_set,
            "hi_sdio_complete_send": sdk_complete,
            "hi_sdio_set_pad_admatab": sdk_pad,
            "hi_sdio_send_data": sdk_send,
            "hi_sdio_get_extend_info": sdk_get,
            "hi_sdio_padding_xfercnt": sdk_padding,
        },
        "target_facts": target,
        "anchors": [
            {"id": "A1-write-extendinfo-body", "status": "strong-body-match" if body_match else "unknown",
             "target": "0x490e20", "source": "libsdio.a:sdio_slave_flash.o:hi_sdio_write_extendinfo",
             "common_offsets": common_offsets,
             "instruction_anchors": target_anchor_evidence,
             "scope": "reviewed instruction fingerprint plus source relocation; not general semantic equivalence",
             "target_offsets": target["write_extendinfo"]["memory_offsets"],
             "sdk_offsets": sdk_write["semantics"]["memory_offsets"]},
            {"id": "A2-extendfunc-layout", "status": "verified" if desc_match else "unknown",
             "target": "descriptor +0x08/+0x0c/+0x10/+0x11/+0x51/+0x54",
             "source": "hi_sdio_extendfunc", "size": source["extendfunc"]["size"]},
            {"id": "A3-callback-struct", "status": "compatible-shape-conditional-registration" if callback_match else "unknown",
             "target": target["callback_slots"], "source": cb_names},
            {"id": "A4-register-constants", "status": "verified" if register_match else "unknown",
             "target": ["0x4034013c", "0x40340140"],
             "source": {"base": 0x40340000, "credit": 0x13C, "extend": 0x140}},
            {"id": "A5-admatable", "status": "source-only" if source["admatable"]["size"] == 8 else "unknown",
             "target": "0x3f2b5e callsite 4 args", "source": source["admatable"]},
            {"id": "A6-prototype-arity", "status": "source-prototypes-target-candidate" if arity_match else "unknown",
             "target": "callsites", "source": proto_arity},
        ],
        "candidates": candidates,
        "exclusions": exclusions,
        "version_comparison": VERSION_COMPARISON,
        "version_comparison_provenance": "revision files independently fetched in acceptance_rom_abi_review_20261025/upstream_version_probe.json; this check validates table consistency only; tag-to-commit refs and exact target build unproven",
        "copy_abi_review": {"sdk_copy_relocation": "memcpy_s at section +0x28",
                            "sdk_explicit_registers": ["a0", "a1", "a2", "a3"],
                            "fifth_argument_setup": "not observed in pinned function",
                            "conclusion": "5-vs-4 exclusion retracted; exact target ROM identity remains candidate"},
        "version_match": {
            "sdk_tag": PINNED_TAG, "sdk_commit": PINNED_COMMIT,
            "target_release": "48.101.170.15",
            "status": "implementation/ABI shape matched; exact target SDK release and ROM address map unproven",
        },
        "address_map": {"status": "missing",
                        "reason": "pinned SDK has no ROM symbol/address map for 0x3f...; candidates remain unproven at address level"},
        "checks": checks,
        "limitations": [
            "No runtime/RAM/wire capture; source match is static.",
            "0x3f... ROM function addresses are candidates, not proven by a ROM map.",
            "Callback table slot order/arity matches hi_sdio_intcallback; target function bodies are target-specific, not the SDK sample implementations.",
            "Argument setup alone does not prove prototype arity; the SDK memcpy_s relocation has the same explicit a0..a3 setup as target.",
            "The pinned object names memcpy_s by relocation, but no target ROM map/body proves 0x3fb822 identity.",
            "Callback slot names are conditional on the candidate register API; source ADMA layout is not target ROM implementation proof.",
            "Library object functions are relocatable; target linked addresses are not proven equal to object symbol values.",
        ],
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", "--json", dest="out", default=str(OUT))
    ap.add_argument("--force-check-failure", action="store_true")
    args = ap.parse_args(argv)
    ev = build_matrix()
    if args.force_check_failure:
        ev["checks"]["forced_failure"] = False
    Path(args.out).write_text(json.dumps(ev, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"source commit: {ev['source']['commit']}")
    print(f"write_extendinfo body: {ev['checks']['write_extendinfo_body_match']}")
    print(f"extendfunc layout: {ev['checks']['extendfunc_layout_match']}")
    print(f"callback struct: {ev['checks']['callback_struct_match']}")
    print(f"registers: {ev['checks']['register_constants_match']}")
    print(f"checks: {json.dumps(ev['checks'], sort_keys=True)}")
    print(f"json: {args.out}")
    return 0 if all(ev["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
