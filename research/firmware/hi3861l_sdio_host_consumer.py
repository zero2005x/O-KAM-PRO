#!/usr/bin/env python3
"""Host-side SDIO extend-block consumer analysis for hichannel.ko.

Read-only ET_REL/MIPS analysis plus a pure host-decoder model.  ET_REL
section offsets and file offsets are kept distinct; all module addresses in
this file are module-relative (section-relative), not loaded runtime VAs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODULE = HERE / "rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko"
CODE = HERE / "analysis/hi3861_code.bin"
OUT = HERE / "sdio_host_consumer_evidence.json"
MODULE_SHA = "49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441"
CODE_SHA = "e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7"
FUNC1_BASE = 0x100

# Narrow reviewed fingerprints. These enforce decoded roles/branches, not just SHA.
MATH_WORDS = {
    0x9874: "21980000", 0x9878: "21b80000", 0x9884: "40001524",
    0x9890: "21101701", 0x9894: "10004290", 0x989c: "40390200",
    0x98a0: "22004010", 0x98b4: "21986702", 0x991c: "0100f726",
    0x9920: "d9fff516", 0x992c: "0002702e", 0x9930: "16000016",
    0x9934: "03006426", 0x9938: "ff016426", 0x993c: "00fe0224",
    0x9940: "24208200", 0x9944: "0800028d", 0x9948: "de008214",
    0x9950: "0000c48f", 0x9954: "2618c403", 0x9958: "eaff0224",
    0x9980: "0b100300", 0x998c: "fcff0224", 0x9990: "ecff0010",
    0x9994: "24208200",
}

HCC_WORDS = {24092: '01004390', 24100: '42190300', 24104: '03006330', 24108: '40006324', 24112: '2b288300', 24116: '2e00a010', 24124: '02004390', 24128: '03004590', 24132: '02190300', 24136: '00290500', 24140: '2528a300', 24144: '500025ae', 24304: 'a400258e', 24308: '23208300', 24312: '2118a300', 24316: '500024ae', 24320: 'a40023ae', 24324: '02004390', 24328: '03004590', 24332: '02190300', 24336: '00290500', 24340: '2528a300', 24344: '500025ae', 24364: 'cfff6614', 24384: 'a400248e'}


def reviewed_words(obj: dict, name: str, expected_words: dict) -> list[dict]:
    f = function_slice(obj, name)
    rows = []
    for addr, expected in expected_words.items():
        o = addr - f["module_addr"]
        actual = f["bytes"][o:o+4].hex()
        rows.append({"section_offset": hex(addr), "expected": expected,
                     "actual": actual, "matches": actual == expected})
    return rows


def reviewed_math(obj: dict) -> list[dict]:
    return reviewed_words(obj, "oal_sdio_build_rx_list", MATH_WORDS)


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ---------------- ELF32 ET_REL ----------------

def parse_elf32(data: bytes) -> dict:
    if data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1:
        raise ValueError("not ELF32 little-endian")
    if struct.unpack_from("<H", data, 16)[0] != 1:
        raise ValueError("not ET_REL")
    machine = struct.unpack_from("<H", data, 18)[0]
    (shoff,) = struct.unpack_from("<I", data, 32)
    (shentsize, shnum, shstrndx) = struct.unpack_from("<HHH", data, 46)
    if shentsize != 40 or shoff == 0:
        raise ValueError("bad section table")
    raw = []
    for i in range(shnum):
        raw.append(struct.unpack_from("<IIIIIIIIII", data, shoff + i * 40))
    shstr = raw[shstrndx]
    shstr_bytes = data[shstr[4]:shstr[4] + shstr[5]]

    def name_at(n):
        e = shstr_bytes.find(b"\0", n)
        return shstr_bytes[n:e].decode("utf-8", "replace")

    sections = []
    for i, (name, typ, flags, addr, off, size, link, info, align, entsize) in enumerate(raw):
        sections.append({"index": i, "name": name_at(name), "type": typ, "addr": addr,
                         "file_offset": off, "size": size, "link": link, "info": info,
                         "entsize": entsize, "data": data[off:off + size]})
    symtab = next((s for s in sections if s["type"] == 2), None)
    if symtab is None:
        raise ValueError("no symtab")
    strtab = sections[symtab["link"]]
    symbols = []
    for off in range(0, symtab["size"], 16):
        name, value, size, info, other, shndx = struct.unpack_from("<IIIBBH", symtab["data"], off)
        e = strtab["data"].find(b"\0", name)
        symbols.append({"name": strtab["data"][name:e].decode("utf-8", "replace"),
                        "value": value, "size": size, "info": info, "shndx": shndx})
    rels = []
    for s in sections:
        if s["type"] != 9:  # SHT_REL
            continue
        for off in range(0, s["size"], 8):
            r_off, r_info = struct.unpack_from("<II", s["data"], off)
            sym = r_info >> 8
            typ = r_info & 0xFF
            rels.append({"section": s["name"], "offset": r_off, "type": typ,
                         "sym": sym, "sym_name": symbols[sym]["name"] if sym < len(symbols) else ""})
    return {"data": data, "machine": machine, "sections": sections,
            "symbols": symbols, "relocs": rels}


def symbol(obj: dict, name: str) -> dict:
    found = [s for s in obj["symbols"] if s["name"] == name and s["size"]]
    if not found:
        raise ValueError(f"missing function symbol: {name}")
    return found[0]


def function_slice(obj: dict, name: str) -> dict:
    s = symbol(obj, name)
    if s["shndx"] == 0 or s["shndx"] >= len(obj["sections"]):
        raise ValueError(f"symbol without section: {name}")
    sec = obj["sections"][s["shndx"]]
    if s["value"] + s["size"] > sec["size"]:
        raise ValueError(f"symbol outside section: {name}")
    return {"symbol": s, "section": sec, "module_addr": s["value"],
            "file_offset": sec["file_offset"] + s["value"],
            "bytes": sec["data"][s["value"]:s["value"] + s["size"]]}


def relocs_in_function(obj: dict, func: dict) -> list[dict]:
    lo, hi = func["module_addr"], func["module_addr"] + func["symbol"]["size"]
    return [r for r in obj["relocs"] if r["section"] == ".rel" + func["section"]["name"] and lo <= r["offset"] < hi]


# ---------------- MIPS32 decoder ----------------

def sext(v: int, bits: int) -> int:
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


def decode(word: int, addr: int) -> dict:
    op = word >> 26
    rs = (word >> 21) & 31
    rt = (word >> 16) & 31
    rd = (word >> 11) & 31
    sh = (word >> 6) & 31
    fn = word & 63
    imm = word & 0xffff
    simm = sext(imm, 16)
    r = {"addr": addr, "word": word, "op": op, "rs": rs, "rt": rt, "rd": rd,
         "sh": sh, "fn": fn, "imm": imm, "simm": simm, "text": "", "branch": None}
    names_i = {0x08: "addi", 0x09: "addiu", 0x0a: "slti", 0x0b: "sltiu",
               0x0c: "andi", 0x0d: "ori", 0x0f: "lui", 0x20: "lb", 0x21: "lh",
               0x23: "lw", 0x24: "lbu", 0x25: "lhu", 0x28: "sb", 0x29: "sh",
               0x2b: "sw"}
    if op in names_i:
        r["text"] = f"{names_i[op]} ${rt}, {simm}(${rs})" if op not in (0x0f, 0x08, 0x09, 0x0a, 0x0b, 0x0c, 0x0d) else f"{names_i[op]} ${rt}, ${rs}, {simm}"
        if op == 0x0f:
            r["text"] = f"lui ${rt}, 0x{imm:x}"
    elif op in (0x04, 0x05):
        r["text"] = f"{'beq' if op == 0x04 else 'bne'} ${rs}, ${rt}, {simm}"
        r["branch"] = addr + 4 + (simm << 2)
    elif op in (0x06, 0x07):
        r["text"] = f"{'blez' if op == 0x06 else 'bgtz'} ${rs}, {simm}"
        r["branch"] = addr + 4 + (simm << 2)
    elif op in (0x14, 0x15):
        r["text"] = f"{'beql' if op == 0x14 else 'bnel'} ${rs}, ${rt}, {simm}"
        r["branch"] = addr + 4 + (simm << 2)
    elif op == 0x02:
        r["text"] = f"j 0x{(addr + 4) & 0xf0000000 | ((word & 0x3ffffff) << 2):x}"
    elif op == 0x03:
        r["text"] = f"jal 0x{((addr + 4) & 0xf0000000) | ((word & 0x3ffffff) << 2):x}"
    elif op == 0x00:
        names_r = {0x00: "sll", 0x02: "srl", 0x03: "sra", 0x04: "sllv", 0x06: "srlv",
                   0x08: "jr", 0x09: "jalr", 0x0a: "movz", 0x0b: "movn",
                   0x20: "add", 0x21: "addu", 0x23: "subu", 0x24: "and", 0x25: "or",
                   0x26: "xor", 0x2a: "slt", 0x2b: "sltu"}
        r["text"] = names_r.get(fn, f"special(0x{fn:x})")
        if fn in (0x00, 0x02, 0x03):
            r["text"] += f" ${rd}, ${rt}, {sh}"
        elif fn in (0x08, 0x09):
            r["text"] += f" ${rs}"
    else:
        r["text"] = f"opcode(0x{op:x})"
    return r


def disassemble(func: dict) -> list[dict]:
    data = func["bytes"]
    out = []
    for off in range(0, len(data) - 3, 4):
        i = decode(struct.unpack_from("<I", data, off)[0], func["module_addr"] + off)
        out.append(i)
    # mark branch delay slots
    for idx, i in enumerate(out[:-1]):
        if i["op"] in (0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x14, 0x15) or \
           (i["op"] == 0 and i["fn"] in (0x08, 0x09)):
            out[idx + 1]["delay_slot"] = True
    return out


def reloc_file_offset(obj: dict, addr: int) -> int | None:
    relsec = next((s for s in obj["sections"] if s["name"] == ".rel.text"), None)
    if relsec is None:
        return None
    text_rels = [r for r in obj["relocs"] if r["section"] == ".rel.text"]
    for idx, r in enumerate(text_rels):
        if r["offset"] == addr:
            return relsec["file_offset"] + idx * 8 + 4
    return None


def cpu_from_host(host_off: int) -> int:
    return FUNC1_BASE + host_off


def reloc_at(obj: dict, addr: int, section: str = ".rel.text") -> dict | None:
    for r in obj["relocs"]:
        if r["offset"] == addr and r["section"] == section:
            return r
    return None


def writes(i: dict) -> set[int]:
    if i["op"] in (0x08, 0x09, 0x0a, 0x0b, 0x0c, 0x0d, 0x0e, 0x0f,
                   0x20, 0x21, 0x23, 0x24, 0x25, 0x30):
        return {i["rt"]} - {0}
    if i["op"] == 0:
        if i["fn"] == 8: return set()
        return {i["rd"]} - {0}
    if i["op"] == 3: return {31}
    if i["op"] in (2, 4, 5, 6, 7, 0x14, 0x15, 0x28, 0x29, 0x2b): return set()
    return set(range(1, 32))  # unknown instruction: conservative invalidation


def resolve_jalr(func: dict, obj: dict, pc: int, reg: int) -> str | None:
    """Narrow HI16/LO16 def-use proof, zero-addend named symbols only.

    This is a straight-line local window, not general MIPS relocation/linking.
    An overwritten target register or intervening control transfer fails closed.
    """
    ins = {i["addr"]: i for i in disassemble(func)}
    section = ".rel" + func["section"]["name"]
    token = None
    for a in range(pc - 24, pc, 4):
        i = ins.get(a)
        if not i: continue
        reloc = reloc_at(obj, a, section)
        if i["op"] == 0x0f and i["rt"] == reg:
            token = (reloc, None) if reloc and reloc["type"] == 5 and i["imm"] == 0 else None
        elif i["op"] == 9 and i["rs"] == reg and i["rt"] == reg:
            hi = token[0] if token else None
            token = (hi, reloc) if (hi and reloc and reloc["type"] == 6 and
                reloc["sym"] == hi["sym"] and reloc["sym_name"] == hi["sym_name"] and
                reloc["sym_name"] and i["simm"] == 0) else None
        elif reg in writes(i): token = None
        if i["op"] in (2, 3, 4, 5, 6, 7, 0x14, 0x15) or (i["op"] == 0 and i["fn"] in (8, 9)):
            token = None
    return token[0]["sym_name"] if token and token[1] else None


def call_args(func: dict, obj: dict, pc: int) -> dict:
    """Conservative local constant propagation including the call delay slot.

    Loads/moves from unknown values invalidate prior constants. Relocated values
    and caller-saved state across earlier calls are not treated as literals.
    No general CFG/alias analysis is claimed.
    """
    ins = {i["addr"]: i for i in disassemble(func)}
    vals = {i: None for i in range(32)}; vals[0] = 0
    for a in range(pc - 32, pc + 5, 4):
        i = ins.get(a)
        if not i: continue
        rs, rt, rd = i["rs"], i["rt"], i["rd"]
        value = None
        reloc = reloc_at(obj, a, ".rel" + func["section"]["name"])
        if not reloc:
            if i["op"] in (8, 9) and vals[rs] is not None: value = (vals[rs]+i["simm"]) & 0xffffffff
            elif i["op"] == 0x0d and vals[rs] is not None: value = vals[rs] | i["imm"]
            elif i["op"] == 0x0f: value = i["imm"] << 16
            elif i["op"] == 0 and i["fn"] in (0x21, 0x25) and vals[rs] is not None and vals[rt] is not None:
                value = (vals[rs]+vals[rt]) & 0xffffffff if i["fn"] == 0x21 else vals[rs] | vals[rt]
        dests = writes(i)
        for dest in dests: vals[dest] = None
        if len(dests) == 1: vals[next(iter(dests))] = value
        # Earlier calls/branches terminate the known straight-line state.
        if a != pc and (i["op"] in (2, 3, 4, 5, 6, 7, 0x14, 0x15) or (i["op"] == 0 and i["fn"] in (8, 9))):
            vals = {j: None for j in range(32)}; vals[0] = 0
    return {f"a{i-4}": vals[i] for i in (4, 5, 6, 7)}


def find_calls(obj: dict, func_name: str, target_names: set[str]) -> list[dict]:
    func = function_slice(obj, func_name)
    ins = disassemble(func)
    out = []
    for i in ins:
        if i["op"] == 0x00 and i["fn"] in (0x08, 0x09):
            target = resolve_jalr(func, obj, i["addr"], i["rs"])
            if target in target_names:
                out.append({"site": i["addr"], "target": target,
                            "args": call_args(func, obj, i["addr"]),
                            "delay_slot": ins[ins.index(i) + 1]["text"] if ins.index(i) + 1 < len(ins) else None})
    return out


# ---------------- host decoder model ----------------

def align4(x: int) -> int:
    return (x + 3) & ~3


def align512(x: int) -> int:
    return (x + 0x1FF) & ~0x1FF


def host_total_aligned(total: int) -> int:
    # oal_sdio_build_rx_list: total < 0x200 -> align4, else align512.
    return align4(total) if total < 0x200 else align512(total)


def encode_spans(spans: list[int]) -> bytes:
    regs = bytearray(64)
    for i, span in enumerate(spans[:64]):
        regs[i] = (span >> 5) & 0xFF
    return bytes(regs)


def decode_comm_reg(regs: bytes, total_field: int, limit: int = 64) -> dict:
    """Reconstruct oal_sdio_build_rx_list's comm_reg loop.

    regs is the 64-byte comm_reg array (host block +0x10).  The loop reads
    bytes until a zero, shifts by 5, sums, then compares align(total) with
    the 32-bit total field (host block +0x8).
    """
    if not 1 <= limit <= 64:
        raise ValueError("model loop limit must be 1..64")
    if len(regs) < limit:
        raise ValueError("regs shorter than loop limit")
    spans, total, zero = [], 0, False
    for i in range(limit):
        b = regs[i]
        if b == 0:
            zero = True
            break
        span = b << 5
        spans.append(span)
        total += span
    aligned = host_total_aligned(total)
    return {"count": len(spans), "spans": spans, "total": total,
            "aligned_total": aligned, "total_field": total_field,
            "total_matches": aligned == total_field,
            "zero_terminated": zero, "truncated_at_limit": len(spans) == limit and not zero,
            "length_field_matches": aligned == total_field,
            "accepts": aligned == total_field and len(spans) > 0,
            "modeled_return": 0 if aligned == total_field and spans else (-22 if aligned == total_field else None),
            "assumptions": "valid initially empty list and nonnull context; allocations/IRQ helpers succeed; only length check and final empty-list return modeled"}


def hcc_header(block: bytes, netbuf_len: int | None = None) -> dict:
    if len(block) < 4:
        raise ValueError("short HCC header")
    typ = (block[0] >> 4) & 7
    header_len = 0x40 + ((block[1] >> 5) & 3)
    field = ((block[2] >> 4) | (block[3] << 4)) & 0xFFF
    stripped = None if netbuf_len is None else netbuf_len >= header_len
    start = None if stripped is None else (header_len if stripped else 0)
    return {"type": typ, "header_len": header_len, "field12": field,
            "payload_start": header_len, "candidate_payload_end": header_len + field,
            "header_stripped": stripped, "effective_start_offset": start,
            "type1_sink_length": field if typ == 1 else None,
            "field_fits_after_header": None if netbuf_len is None else header_len + field <= netbuf_len,
            "scope": "field arithmetic; 0x5e30/34 gates strip; short path still reads field; payload-fit rejection not established"}


# ---------------- evidence ----------------

def analyze(ko: bytes, *, allow_mutated_module: bool = False) -> dict:
    if sha256(ko) != MODULE_SHA and not allow_mutated_module:
        raise ValueError("module SHA mismatch")
    code = CODE.read_bytes()
    if sha256(code) != CODE_SHA:
        raise ValueError("MCU code SHA mismatch")
    obj = parse_elf32(ko)
    f_do = function_slice(obj, "oal_sdio_do_isr")
    f_build = function_slice(obj, "oal_sdio_build_rx_list")
    f_credit = function_slice(obj, "oal_sdio_get_credit")
    f_msg = function_slice(obj, "oal_sdio_msg_irq")
    f_send = function_slice(obj, "oal_sdio_send_msg")
    f_hcc = function_slice(obj, "hcc_adapt_rx_data_process")
    f_rx = function_slice(obj, "hcc_transfer_rx_data_handler")

    calls = {}
    for fn in ("oal_sdio_do_isr", "oal_sdio_build_rx_list", "oal_sdio_get_credit",
               "oal_sdio_msg_irq", "oal_sdio_send_msg"):
        calls[fn] = find_calls(obj, fn, {"sdio_memcpy_fromio", "sdio_readl",
                                         "sdio_writel", "sdio_readsb", "sdio_writesb",
                                         "sdio_writeb"})

    def one(fn, target):
        xs = [c for c in calls[fn] if c["target"] == target]
        if len(xs) != 1:
            raise ValueError(f"expected one {target} in {fn}, got {len(xs)}")
        return xs[0]

    read_block = one("oal_sdio_do_isr", "sdio_memcpy_fromio")
    credit_read = one("oal_sdio_get_credit", "sdio_memcpy_fromio")
    msg_read = one("oal_sdio_msg_irq", "sdio_readl")
    send_write = one("oal_sdio_send_msg", "sdio_writel")

    ins_build = {i["addr"]: i for i in disassemble(f_build)}
    ins_hcc = {i["addr"]: i for i in disassemble(f_hcc)}

    # Actual host decode anchors.
    anchors = {
        "block_read_site": read_block["site"],
        "block_read_offset": read_block["args"]["a2"],
        "block_read_len": read_block["args"]["a3"],
        "credit_read_site": credit_read["site"],
        "credit_read_offset": credit_read["args"]["a2"],
        "credit_read_len": credit_read["args"]["a3"],
        "msg_read_site": msg_read["site"],
        "msg_read_offset": msg_read["args"]["a1"],
        "send_write_site": send_write["site"],
        "send_write_offset": send_write["args"]["a2"],
        "build_byte_load": ins_build[0x9894]["text"],
        "build_shift": ins_build[0x989C]["sh"],
        "build_limit": ins_build[0x9884]["simm"],
        "build_total_load": ins_build[0x9944]["text"],
        "build_zero_branch": ins_build[0x98A0]["text"],
        "build_total_compare": ins_build[0x9948]["text"],
        "reviewed_instruction_words": reviewed_math(obj),
        "build_align4_add": ins_build[0x9934]["text"],
        "build_align512_add": ins_build[0x9938]["text"],
        "build_align_mask": ins_build[0x993C]["text"],
        "hcc_byte1_load": ins_hcc[0x5E1C]["text"],
        "hcc_header_add": ins_hcc[0x5E2C]["simm"],
        "hcc_byte2_load": ins_hcc[0x5E3C]["text"],
        "hcc_byte3_load": ins_hcc[0x5E40]["text"],
        "hcc_data_ptr_load": ins_hcc[0x5EF0]["text"],
        "hcc_data_advance": ins_hcc[0x5EF8]["text"],
        "hcc_header_shift": ins_hcc[0x5E24]["sh"],
        "hcc_header_mask": ins_hcc[0x5E28]["imm"],
        "hcc_field_shift2": ins_hcc[0x5E44]["sh"],
        "hcc_field_shift3": ins_hcc[0x5E48]["sh"],
        "hcc_data_sub": ins_hcc[0x5EF4]["text"],
        "hcc_len_store": ins_hcc[0x5EFC]["text"],
        "hcc_ptr_store": ins_hcc[0x5F00]["text"],
    }

    addresses = [
        {"host_offset": 0x0C, "cpu_offset": 0x10C, "api": "sdio_readl", "source": "SDIO_AHB_XFER_COUNT"},
        {"host_offset": 0x24, "cpu_offset": 0x124, "api": "sdio_writel", "source": "SDIO_HOST_MSG"},
        {"host_offset": 0x28, "cpu_offset": 0x128, "api": "sdio_readl", "source": "SDIO_ARM_HOST"},
        {"host_offset": 0x30, "cpu_offset": 0x130, "api": "sdio_memcpy_fromio", "source": "block read base (0x30..0x7f)"},
        {"host_offset": 0x3C, "cpu_offset": 0x13C, "api": "sdio_memcpy_fromio", "source": "SDIO_FUN1_CREDIT_INFO_BASE"},
        {"host_offset": 0x38, "cpu_offset": 0x138, "api": "block+0x08", "source": "host total field; MCU write path unproven"},
        {"host_offset": 0x40, "cpu_offset": 0x140, "api": "block+0x10", "source": "SDIO_FUN1_EXTEND_REG_BASE"},
    ]

    # Negative direct-offset scan over all SDIO calls in the module.
    all_calls = []
    scan_missing = []
    for fn in ("oal_sdio_do_isr", "oal_sdio_get_credit", "oal_sdio_msg_irq",
               "oal_sdio_send_msg", "oal_sdio_data_sg_irq", "oal_sdio_dev_init",
               "oal_sdio_transfer_rx_reserved_buff", "oal_sdio_tranfer_commit_memory"):
        try:
            for c in find_calls(obj, fn, {"sdio_memcpy_fromio", "sdio_readl",
                                          "sdio_writel", "sdio_readsb", "sdio_writesb",
                                          "sdio_writeb"}):
                all_calls.append({"function": fn, **c})
        except ValueError as exc:
            scan_missing.append({"function": fn, "reason": str(exc)})
    for c in all_calls:
        c["offset"] = c["args"].get("a2") if c["target"] in ("sdio_memcpy_fromio", "sdio_readsb", "sdio_writel", "sdio_writeb", "sdio_writesb") else c["args"].get("a1")
    direct_extend = [c for c in all_calls if c["offset"] in (0x13C, 0x140)]

    # Pure decoder cases, including explicitly non-representable raw spans.
    n_cases = {}
    for n in (1, 4, 31, 32):
        spans = [0x60] * n
        regs = encode_spans(spans)
        field = host_total_aligned(n * 0x60)
        n_cases[str(n)] = decode_comm_reg(regs, field)
    mixed = [0x20, 0x40, 0x60, 0x80]
    mixed_field = host_total_aligned(sum(mixed))
    mixed_dec = decode_comm_reg(encode_spans(mixed), mixed_field)
    zero_dec = decode_comm_reg(bytes(64), 0)
    trailing = bytearray(64)
    trailing[0] = 1
    trailing[2] = 2
    trailing_dec = decode_comm_reg(bytes(trailing), 0x20)
    trunc_dec = decode_comm_reg(bytes([1] * 64), host_total_aligned(64 * 0x20), limit=64)
    mismatch = decode_comm_reg(encode_spans([0x60]), 0x40)
    raw_unaligned = encode_spans([20, 40, 60, 80])
    unaligned_dec = decode_comm_reg(raw_unaligned, 0)

    checks = {
        "module_sha256": sha256(ko) == MODULE_SHA,
        "reviewed_math_words_match": all(x["matches"] for x in reviewed_math(obj)),
        "reviewed_hcc_words_match": all(x["matches"] for x in reviewed_words(obj, "hcc_adapt_rx_data_process", HCC_WORDS)),
        "code_sha256": sha256(code) == CODE_SHA,
        "et_rel_mips": obj["machine"] == 8,
        "block_read_offset_30": read_block["args"]["a2"] == 0x30,
        "block_read_len_50": read_block["args"]["a3"] == 0x50,
        "credit_offset_3c": credit_read["args"]["a2"] == 0x3C,
        "credit_len_4": credit_read["args"]["a3"] == 4,
        "msg_offset_28": msg_read["args"]["a1"] == 0x28,
        "write_offset_24": send_write["args"]["a2"] == 0x24,
        "build_shift_5": anchors["build_shift"] == 5,
        "build_byte_10": anchors["build_byte_load"].startswith("lbu $2, 16($2)"),
        "build_limit_64": anchors["build_limit"] == 0x40,
        "build_zero_branch": anchors["build_zero_branch"].startswith("beq $2, $0"),
        "build_total_compare": anchors["build_total_compare"].startswith("bne $4, $2"),
        "build_align4": anchors["build_align4_add"].startswith("addiu $4, $19, 3"),
        "build_align512": anchors["build_align512_add"].startswith("addiu $4, $19, 511"),
        "build_align_mask": anchors["build_align_mask"].startswith("addiu $2, $0, -512"),
        "decode_n1": n_cases["1"]["accepts"] and n_cases["1"]["count"] == 1,
        "decode_n4": n_cases["4"]["accepts"] and n_cases["4"]["count"] == 4,
        "decode_n31": n_cases["31"]["accepts"] and n_cases["31"]["aligned_total"] == 0xC00,
        "decode_n32": n_cases["32"]["accepts"] and n_cases["32"]["aligned_total"] == 0xC00,
        "decode_mixed": mixed_dec["accepts"] and mixed_dec["spans"] == mixed,
        "decode_zero": zero_dec["total_matches"] and not zero_dec["accepts"] and zero_dec["modeled_return"] == -22,
        "decode_zero_trailing_ignored": trailing_dec["accepts"] and trailing_dec["count"] == 1,
        "decode_truncated_64": trunc_dec["truncated_at_limit"] and trunc_dec["count"] == 64,
        "decode_mismatch_rejected": not mismatch["accepts"],
        "unaligned_span_not_representable": unaligned_dec["count"] == 0,
        "hcc_header_0x40": hcc_header(b"\x01\x00\x00\x00")["header_len"] == 0x40,
        "hcc_type_0": hcc_header(b"\x01\x00\x00\x00")["type"] == 0,
        "hcc_header_shift_5": anchors["hcc_header_shift"] == 5,
        "hcc_header_mask_3": anchors["hcc_header_mask"] == 3,
        "hcc_field_shift2_4": anchors["hcc_field_shift2"] == 4,
        "hcc_field_shift3_4": anchors["hcc_field_shift3"] == 4,
        "hcc_data_advance_addu": anchors["hcc_data_advance"].startswith("addu"),
        "hcc_len_store_50": anchors["hcc_len_store"].startswith("sw $4, 80"),
        "hcc_ptr_store_a4": anchors["hcc_ptr_store"].startswith("sw $3, 164"),
        "direct_extend_scan_empty": not direct_extend,
    }
    return {
        "schema": "okam.hi3861l.sdio_host_consumer_evidence.v2",
        "inputs": {"module": {"path": str(MODULE), "sha256": sha256(ko), "size": len(ko)},
                   "mcu_code": {"path": str(CODE), "sha256": sha256(code), "size": len(code)}},
        "module_elf": {"type": "ET_REL", "machine": "MIPS", "flags": "noreorder, o32, mips32",
                       "text_section_file_offset": next(s["file_offset"] for s in obj["sections"] if s["name"] == ".text"),
                       "text_size": next(s["size"] for s in obj["sections"] if s["name"] == ".text")},
        "functions": {name: {"module_addr": f["module_addr"], "file_offset": f["file_offset"],
                             "size": f["symbol"]["size"], "section": f["section"]["name"]}
                      for name, f in {"oal_sdio_do_isr": f_do, "oal_sdio_build_rx_list": f_build,
                                      "oal_sdio_get_credit": f_credit, "oal_sdio_msg_irq": f_msg,
                                      "oal_sdio_send_msg": f_send,
                                      "hcc_adapt_rx_data_process": f_hcc,
                                      "hcc_transfer_rx_data_handler": f_rx}.items()},
        "address_translation": {
            "rule": "candidate mapping: host sdio function-relative offset + 0x100 = CPU FUN1 offset; CPU 0x40340000 base",
            "status": "cross-end structural candidate; explicit bus/CPU address-translation source not established",
            "table": addresses,
            "evidence": "host 0x3c vs CPU 0x4034013c, host 0x24 vs CPU 0x40340124, host 0x28 vs CPU 0x40340128",
        },
        "host_reads": [
            {"function": "oal_sdio_do_isr", **read_block,
             "covers": "CPU 0x130..0x17f; block+0x10 = CPU 0x140 comm_reg"},
            {"function": "oal_sdio_get_credit", **credit_read,
             "covers": "CPU 0x13c credit_info (4 bytes)"},
            {"function": "oal_sdio_msg_irq", **msg_read,
             "covers": "CPU 0x128 host message register"},
        ],
        "host_decode": {
            "function": "oal_sdio_build_rx_list",
            "anchors": anchors,
            "algorithm": "for i<64: b=block[0x10+i]; if b==0 stop; span=b<<5; total+=span; aligned=align4(total) if total<0x200 else align512(total); compare aligned to u32le(block[0x8])",
            "count_source": "zero byte termination, not a count field",
            "success_scope": "length comparison plus final nonempty list required; allocation/error paths not modeled",
            "max_entries": anchors["build_limit"],
            "zero_terminator": True,
            "total_compare": "block+0x8",
            "total_field_cpu_offset": "0x138",
            "total_field_origin": "unproven: MCU writes g_sdio_info+0x30 (RAM), not a reviewed SDIO 0x138 write",
        },
        "hcc_header": {
            "reviewed_instruction_words": reviewed_words(obj, "hcc_adapt_rx_data_process", HCC_WORDS),
            "function": "hcc_adapt_rx_data_process",
            "type": "(byte0>>4)&7",
            "header_len": "0x40+((byte1>>5)&3)",
            "field12": "payload_len = ((byte2>>4)|(byte3<<4))&0xfff (host parser; existing kernel bridge doc)",
            "data_advance": "netbuf data pointer + header_len",
            "payload_boundary": "type1: if netbuf length >= header_len, advance data by header_len; short path skips strip but still uses field12; payload-fit rejection not established; type0 goes to wal_rx_data_proc",
            "app_payload_from_span": "no: span is the transport netbuf size; host strips header_len before application processing",
        },
        "decoder_cases": {"n1": n_cases["1"], "n4": n_cases["4"],
                          "n31": n_cases["31"], "n32": n_cases["32"],
                          "mixed": mixed_dec, "zero": zero_dec,
                          "zero_with_trailing_nonzero": trailing_dec,
                          "truncated64": trunc_dec, "mismatch": mismatch,
                          "raw_unaligned": {"encoded": raw_unaligned.hex(), "decoded": unaligned_dec}},
        "relocations": {name: [{"offset": r["offset"], "type": r["type"], "symbol": r["sym_name"]}
                                 for r in relocs_in_function(obj, fn)]
                        for name, fn in {"oal_sdio_do_isr": f_do, "oal_sdio_get_credit": f_credit,
                                         "oal_sdio_msg_irq": f_msg, "oal_sdio_send_msg": f_send}.items()},
        "sdio_call_scan": {"calls": all_calls, "direct_extend_hits": direct_extend,
                           "missing_functions": scan_missing,
                           "coverage": "listed eight functions; local 24-byte zero-addend named HI16/LO16 window; not general alias/CFG resolution"},
        "checks": checks,
        "limitations": [
            "ET_REL module-relative addresses are not loaded runtime VAs.",
            "No runtime/RAM/wire observation; host and MCU are not executed.",
            "Host block+0x8 total maps to CPU 0x138; the MCU write path to 0x138 is not proven (MCU source writes g_sdio_info+0x30, not a register).",
            "Host block+0x10 to CPU 0x140 is a structural cross-end candidate: +0x100 is inferred, not an explicit bus mapping proof.",
            "HCC payload_len is the host parser's 12-bit field (see HI3861L_KERNEL_BRIDGE.md); the MCU-side producer of the same field is outside this module.",
            "No direct 0x140/0x13c hit was resolved in the listed functions/local windows; unresolved calls, nonzero addends, alias and other functions remain uncovered.",
        ],
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--module", default=str(MODULE))
    ap.add_argument("--out", "--json", dest="out", default=str(OUT))
    ap.add_argument("--force-check-failure", action="store_true")
    args = ap.parse_args(argv)
    ev = analyze(Path(args.module).read_bytes())
    if args.force_check_failure:
        ev["checks"]["forced_failure"] = False
    Path(args.out).write_text(json.dumps(ev, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"module sha256: {ev['inputs']['module']['sha256']}")
    print(f"block read: {ev['host_reads'][0]['args']}")
    print(f"decode n1/n4/n31/n32: {[ev['decoder_cases'][k]['accepts'] for k in ('n1','n4','n31','n32')]}")
    print(f"checks: {json.dumps(ev['checks'], sort_keys=True)}")
    print(f"json: {args.out}")
    return 0 if all(ev["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
