#!/usr/bin/env python3
"""Reproducible static extraction for the type=99 Hi3861L image and host protocol.

Read-only.  Reuses hi3861l_image.py for the container/LZMA parse, then:

  * materialises payload / nested / body / code under analysis/
  * parses the 61-entry host command table at encoder file 0x4ba0bc
  * parses the 62-entry MCU command-name table at body 0x864e4
  * maps host hi_channel_send_dev_msg call sites to command indices
  * parses the host RX jump table at encoder vaddr 0x72377c
  * writes hi3861l_commands.csv and hi3861l_static.json

No target execution, no device access, no network.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import hi3861l_image as image  # noqa: E402

FW = HERE / "firmware_48.101.170.15.bin"
ENCODER = HERE / "rootfs_extract/usr/bin/encoder"
PART_DATA_OFFSET = 0x6F2068
PART_SIZE = 378_080
HOST_TABLE_FILE = 0x4BA0BC
HOST_TABLE_VADDR = 0x8CA0BC
HOST_TABLE_ENTRIES = 61
HOST_TABLE_STRIDE = 45
TX_FUNC = 0x4D2DAC
RX_TABLE_VADDR = 0x72377C
RX_TABLE_ENTRIES = 58
RX_DEFAULT = 0x4D2D28
MCU_TABLE_BODY = 0x864E4
MCU_LOAD_BASE = 0x40D3C0
MCU_CMD_TABLE_IMAGE = 0x93570
MCU_CMD_ENTRY_SIZE = 12
MCU_TABLE_END = 0x86A20

TX_CALLERS = {
    0: ["0x4c705c"], 1: ["0x4c7098"], 2: ["0x4c6f68", "0x4c6fac"],
    3: ["0x4cbdf4"], 6: ["0x4d30f4", "0x4d3394"], 8: ["0x4c9050"],
    9: ["0x4c9094"], 10: ["0x4c90e4"], 11: ["0x4c9120"],
    12: ["0x4c9274", "0x4ca140"],
    13: ["0x4c92b0", "0x4ca164", "0x4ca32c"],
    14: ["0x4c9160"], 15: ["0x4c919c"],
    17: ["0x4c8290", "0x4c84e0", "0x4c8720"],
    19: ["0x4c7c54", "0x4c7c74"], 20: ["0x4c70d4"], 21: ["0x4c9238"],
    22: ["0x4c7018"], 23: ["0x4c7d38"], 24: ["0x4c7110"],
    26: ["0x4c89d8"], 27: ["0x4c7154"], 28: ["0x4c7198"],
    29: ["0x4c71d4"], 30: ["0x4c7218"], 31: ["0x4c7298"],
    32: ["0x4c80d4"], 34: ["0x4c79f8"], 35: ["0x4c7a98"],
    36: ["0x4c8b9c"], 37: ["0x4c7ad4"], 38: ["0x4c7cc0"],
    45: ["0x4d3400"], 46: ["0x4c92f0"], 47: ["0x4c9358"],
    49: ["0x4c7e34"], 50: ["0x4c75d0", "0x4c7880", "0x4c791c"],
    51: ["0x4c72d4"], 53: ["0x4c94bc"], 55: ["0x4c7314"],
    56: ["0x4c795c"], 58: ["0x4c725c"], 60: ["0x4c7b10"],
}

RX_HANDLERS = {
    0: "0x4d2604", 1: "0x4d2770", 3: "0x4d27f0", 6: "0x4d2824",
    13: "0x4d2810", 20: "0x4d2848", 23: "0x4d28b8", 24: "0x4d290c",
    31: "0x4d2a04", 35: "0x4d2a58", 38: "0x4d2ba0", 45: "0x4d2bb0",
    51: "0x4d2c64", 57: "0x4d2c8c",
}

FIELDS = {
    0: "packet[1..?] -> MAC path; exact length unproven",
    1: "packet[1:] IP string -> 0x4cff34",
    6: "packet[1:] state blob -> 0x4d16e4",
    20: "u8 reason -> 0x8ca0b8; nonzero calls 0x4ca838(1)",
    23: "u8 -> 0x921b9a",
    24: 'u8 major, u8 minor, u8 patch -> "%d.%d.%d" at 0x9647ec',
    31: "u8 reset_flag -> 0x8ca0b9",
    35: "u32 big-endian -> sys time path",
    51: "device backup response; fields unresolved",
}
DEST = {20: "0x8ca0b8", 23: "0x921b9a", 24: "0x9647ec", 31: "0x8ca0b9"}


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def host_table(enc: bytes) -> list[dict]:
    out = []
    for i in range(HOST_TABLE_ENTRIES):
        off = HOST_TABLE_FILE + i * HOST_TABLE_STRIDE
        raw = enc[off:off + HOST_TABLE_STRIDE]
        name = raw.split(b"\x00", 1)[0].decode("ascii", "replace")
        out.append({"id": i, "name": name, "file_offset": f"0x{off:x}",
                    "vaddr": f"0x{HOST_TABLE_VADDR + i * HOST_TABLE_STRIDE:x}",
                    "trailing5": raw[40:45].hex()})
    return out


def mcu_table(body: bytes) -> list[dict]:
    out = []
    pos = MCU_TABLE_BODY
    while pos < MCU_TABLE_END:
        if body[pos:pos + 4] == b"cmd_":
            end = body.find(b"\x00", pos)
            name = body[pos:end].decode("ascii", "replace")
            out.append({"id": len(out), "name": name, "body_offset": f"0x{pos:x}"})
            pos = end + 1
        else:
            pos += 1
    return out




def mcu_command_table(code: bytes) -> list[dict]:
    """Authoritative decoder shared with the instruction-backed dispatcher."""
    import hi3861l_dispatcher as disp
    entries = disp.parse_table(code, [])
    return [{
        "index": e["index"], "mcu_index": e["index_field"],
        "table_image_offset": f"0x{int(e['flash_offset'], 16) - MCU_LOAD_BASE:x}",
        "name_ptr": e["name_ptr"], "name": e["name"],
        "handler_ptr": e["handler_ptr"],
        "handler_image_offset": e["handler_image_offset"],
        "handler_runtime": e["handler_ptr"] if not e["handler_is_null"] else None,
    } for e in entries]





def version_handler_bytes(code: bytes) -> dict:
    """Byte-level checks for the version handler at image 0xea42.

    These are raw instruction bytes, not a full semantic decode.  They
    corroborate the constants/stores/len used by the summary.
    """
    def at(off, n):
        return code[off:off + n]
    return {
        "store_0x680a_at_sp9": at(0xEA5C, 4) == bytes.fromhex("a314f100"),
        "store_0xa6_at_sp11": at(0xEA6E, 4) == bytes.fromhex("a305f100"),
        "major_10": at(0xEA90, 2) == bytes.fromhex("2947"),
        "minor_104": at(0xEA8C, 4) == bytes.fromhex("93078006"),
        "patch_166": at(0xEA94, 4) == bytes.fromhex("1308600a"),
        "len_4": at(0xEAAC, 2) == bytes.fromhex("9145"),
        "buffer_sp8": at(0xEAAE, 2) == bytes.fromhex("2800"),
        "call_after_len": at(0xEAB0, 4) == bytes.fromhex("eff01fa9"),
    }


def rx_table(enc: bytes) -> list[dict]:
    base_file = RX_TABLE_VADDR - 0x400000
    out = []
    for i in range(RX_TABLE_ENTRIES):
        ptr = struct.unpack_from("<I", enc, base_file + i * 4)[0]
        out.append({"type": i, "handler": f"0x{ptr:08x}",
                    "default": ptr == RX_DEFAULT})
    return out


def _writes_a0(iw: int) -> bool:
    op = iw >> 26
    if op in (0x08, 0x09, 0x0C, 0x0D, 0x0F,
              0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26,
              0x1A, 0x1B):
        return ((iw >> 16) & 0x1F) == 4
    if op == 0:
        return ((iw >> 11) & 0x1F) == 4 and (iw & 0x3F) not in (8, 9)
    return False


def _is_barrier(iw: int) -> bool:
    op = iw >> 26
    if op in (1, 2, 3, 4, 5, 6, 7, 0x14, 0x15, 0x16, 0x17):
        return True
    if op == 0 and (iw & 0x3F) in (8, 9):
        return True
    return False


def _a0_value(iw: int):
    op = iw >> 26
    if op in (0x09, 0x0D) and ((iw >> 16) & 0x1F) == 4 and ((iw >> 21) & 0x1F) == 0:
        imm = iw & 0xFFFF
        if op == 0x09 and (imm & 0x8000):  # ADDIU is signed
            imm -= 0x10000
        return imm
    if iw == 0x00002021:  # addu a0,zero,zero
        return 0
    return None


def _resolve_a0_site(words: list[int], i: int):
    """Resolve a0 for a call at words[i]; delay-slot override must not fall back."""
    idx = None
    reason = ""
    delay = False
    if i + 1 < len(words) and _writes_a0(words[i + 1]):
        idx = _a0_value(words[i + 1])
        delay = True
        reason = "delay_slot" if idx is not None else "delay_slot_non_immediate"
        return idx, reason, delay
    for back in range(1, 40):
        j = i - back
        if j < 0:
            break
        prev = words[j]
        if _is_barrier(prev):
            reason = "barrier"
            break
        if _writes_a0(prev):
            idx = _a0_value(prev)
            if idx is None:
                reason = "a0_non_immediate"
            break
    else:
        reason = "window_exhausted"
    return idx, reason, delay


def find_tx_callers(enc: bytes) -> dict:
    """Scan direct JAL/BAL sites to hi_channel_send_dev_msg.

    Corrections over the previous scan:
      * REGIMM rt=0 is BLTZ, not BAL; BAL is BGEZAL (rt=17).
      * delay slot (pc+4) is checked first.
      * backward scan stops at the first write to a0 or a basic-block barrier.
      * unresolved call sites are retained, not dropped.
      * indirect JALR sites are counted separately; no claim of completeness.
    """
    base = 0x400000
    words = [struct.unpack_from("<I", enc, i)[0] for i in range(0, 0x482230, 4)]
    sites = []
    by_index: dict[int, list[str]] = {}
    indirect = []
    branch_stats = {"jal": 0, "bal_bgezal": 0, "bltz": 0,
                    "bltzal": 0, "bgez": 0, "jalr": 0}

    for i, iw in enumerate(words):
        pc = base + i * 4
        target = None
        kind = None
        if iw >> 26 == 3:
            branch_stats["jal"] += 1
            target = ((pc + 4) & 0xF0000000) | ((iw & 0x03FFFFFF) << 2)
            kind = "jal"
        elif iw >> 26 == 1:
            rt = (iw >> 16) & 0x1F
            if rt == 0:
                branch_stats["bltz"] += 1
            elif rt == 1:
                branch_stats["bgez"] += 1
            elif rt == 16:
                branch_stats["bltzal"] += 1
            elif rt == 17 and ((iw >> 21) & 0x1F) == 0:
                branch_stats["bal_bgezal"] += 1
                off = iw & 0xFFFF
                off = off - 0x10000 if off & 0x8000 else off
                target = (pc + 4 + (off << 2)) & 0xFFFFFFFF
                kind = "bal"
        if target != TX_FUNC:
            # record possible indirect call sites only for diagnostics
            if iw >> 26 == 0 and (iw & 0x3F) == 9:
                branch_stats["jalr"] += 1
                indirect.append(f"0x{pc:08x}")
            continue

        idx, reason, delay = _resolve_a0_site(words, i)

        site = {
            "pc": f"0x{pc:08x}",
            "kind": kind,
            "a0_index": idx,
            "resolved": idx is not None,
            "reason": reason or "immediate",
            "delay_slot": delay,
        }
        sites.append(site)
        if idx is not None:
            by_index.setdefault(idx, []).append(f"0x{pc:08x}")

    return {
        "function": f"0x{TX_FUNC:08x}",
        "sites": sites,
        "by_index": by_index,
        "unresolved": [s for s in sites if not s["resolved"]],
        "indirect_jalr_count": len(indirect),
        "indirect_jalr_scope": "all JALR sites; target resolution not attempted",
        "branch_stats": branch_stats,
        "stats": {
            "direct_call_sites": len(sites),
            "resolved_sites": sum(1 for s in sites if s["resolved"]),
            "distinct_indices": len(by_index),
            "unresolved_sites": sum(1 for s in sites if not s["resolved"]),
            "indirect_jalr_total": len(indirect),
        },
        "scope": "direct JAL/BAL only; no completeness claim for indirect calls",
    }




def scan_riscv_string_xrefs(code: bytes, lo: int = 0x85A00, hi: int = 0x86A50,
                           gp: int | None = None, load_base: int = 0,
                           targets: list[dict] | None = None) -> dict:
    """Conservative PC-relative/GP scanner with an explicit runtime base.

    ``load_base`` is the MCU runtime address of image offset 0.  ``targets``
    entries are {label, lo, hi} in runtime coordinates; if omitted, the
    legacy lo..hi range is used.  Hits distinguish:
      form  = an address was formed
      read  = a memory load from a known address
      deref = a load through a register previously loaded from memory
    """
    try:
        from capstone import Cs, CS_ARCH_RISCV, CS_MODE_RISCV32, CS_MODE_RISCVC
    except Exception as exc:  # pragma: no cover
        return {"ok": False, "error": f"capstone unavailable: {exc}"}

    if targets is None:
        targets = [{"label": "legacy", "lo": lo, "hi": hi}]
    md = Cs(CS_ARCH_RISCV, CS_MODE_RISCV32 | CS_MODE_RISCVC)
    md.detail = True
    md.skipdata = True
    regs: dict[str, int] = {}
    loaded: set[str] = set()
    if gp is not None:
        regs["gp"] = gp & 0xFFFFFFFF
    hits = []
    deref_unknown = []
    count = 0

    def rn(insn, i):
        return insn.reg_name(insn.operands[i].reg) if len(insn.operands) > i and insn.operands[i].type == 1 else None

    def im(insn, i):
        return insn.operands[i].imm if len(insn.operands) > i and insn.operands[i].type == 2 else None

    def mem(insn):
        for o in insn.operands[1:]:
            if o.type == 3:  # CS_OP_MEM
                return insn.reg_name(o.mem.base), o.mem.disp
        if len(insn.operands) >= 3 and insn.operands[1].type == 1 and insn.operands[2].type == 2:
            return rn(insn, 1), im(insn, 2)
        return None, None

    def record(kind, insn, target):
        if target is None:
            hits.append({"at": f"0x{insn.address:08x}",
                         "image_offset": f"0x{insn.address - load_base:08x}",
                         "target": None, "target_label": "unknown",
                         "kind": kind,
                         "insn": f"{insn.mnemonic} {insn.op_str}"})
            return
        for spec in targets:
            if spec["lo"] <= target <= spec["hi"]:
                hits.append({"at": f"0x{insn.address:08x}",
                             "image_offset": f"0x{insn.address - load_base:08x}",
                             "target": f"0x{target:08x}",
                             "target_label": spec["label"],
                             "kind": kind,
                             "insn": f"{insn.mnemonic} {insn.op_str}"})
                return

    def clear():
        regs.clear()
        loaded.clear()
        if gp is not None:
            regs["gp"] = gp & 0xFFFFFFFF

    for insn in md.disasm(code, load_base):
        count += 1
        try:
            ops = insn.operands
        except Exception:
            continue
        if not ops:
            continue
        rd = rn(insn, 0)
        m = insn.mnemonic

        if m in ("beq", "bne", "blt", "bge", "bltu", "bgeu",
                 "c.beqz", "c.bnez", "jal", "c.jal", "j", "c.j",
                 "jr", "ret", "jalr", "call", "tail"):
            clear()
            continue

        if m == "auipc" and rd is not None:
            regs[rd] = (insn.address + (im(insn, 1) << 12)) & 0xFFFFFFFF
            loaded.discard(rd)
        elif m in ("lui", "c.lui") and rd is not None:
            regs[rd] = (im(insn, 1) << 12) & 0xFFFFFFFF
            loaded.discard(rd)
        elif m in ("c.li", "li") and rd is not None and len(ops) >= 2:
            imm = im(insn, 1)
            if imm is not None:
                regs[rd] = imm & 0xFFFFFFFF
                loaded.discard(rd)
            else:
                regs.pop(rd, None)
                loaded.discard(rd)
        elif m in ("c.mv", "mv") and rd is not None and len(ops) >= 2:
            rs = rn(insn, 1)
            if rs in regs:
                regs[rd] = regs[rs]
                if rs in loaded:
                    loaded.add(rd)
                else:
                    loaded.discard(rd)
            else:
                regs.pop(rd, None)
                loaded.discard(rd)
        elif m in ("addi", "c.addi"):
            if len(ops) >= 3:
                rs, imm = rn(insn, 1), im(insn, 2)
                if rs == "zero" and imm is not None:
                    regs[rd] = imm & 0xFFFFFFFF
                    loaded.discard(rd)
                elif rs in regs and imm is not None:
                    regs[rd] = (regs[rs] + imm) & 0xFFFFFFFF
                    if rs in loaded:
                        loaded.add(rd)
                    else:
                        loaded.discard(rd)
                else:
                    regs.pop(rd, None)
                    loaded.discard(rd)
            elif len(ops) == 2 and rd is not None:
                imm = im(insn, 1)
                if rd in regs and imm is not None:
                    regs[rd] = (regs[rd] + imm) & 0xFFFFFFFF
                    if rd in loaded:
                        loaded.add(rd)
                else:
                    regs.pop(rd, None)
                    loaded.discard(rd)
        elif m in ("add", "c.add"):
            if len(ops) >= 3:
                rs, rt = rn(insn, 1), rn(insn, 2)
            elif len(ops) == 2:
                rs, rt = rd, rn(insn, 1)
            else:
                rs = rt = None
            if rs in regs and rt in regs:
                regs[rd] = (regs[rs] + regs[rt]) & 0xFFFFFFFF
                if rs in loaded or rt in loaded:
                    loaded.add(rd)
                else:
                    loaded.discard(rd)
            else:
                regs.pop(rd, None)
                loaded.discard(rd)
        elif m == "c.addi4spn" and rd is not None and len(ops) >= 3:
            rs, imm = rn(insn, 1), im(insn, 2)
            if rs in regs and imm is not None:
                regs[rd] = (regs[rs] + imm) & 0xFFFFFFFF
                loaded.discard(rd)
            else:
                regs.pop(rd, None)
                loaded.discard(rd)
        elif m in ("lw", "c.lw", "c.lwsp", "ld", "c.ld", "c.ldsp") and rd is not None:
            base, disp = mem(insn)
            if base in regs and disp is not None:
                target = (regs[base] + disp) & 0xFFFFFFFF
                record("deref" if base in loaded else "read", insn, target)
            elif base in loaded and disp is not None:
                # The pointer value is unknown, but this is still a
                # pointer dereference.  Keep it out of target-range hits;
                # it has no verifiable target.
                deref_unknown.append({
                    "at": f"0x{insn.address:08x}",
                    "image_offset": f"0x{insn.address - load_base:08x}",
                    "insn": f"{insn.mnemonic} {insn.op_str}",
                })
            regs.pop(rd, None)
            # A loaded word may be a pointer; mark it, but keep its value
            # unknown.  A later load through it is deref_unknown.
            loaded.add(rd)
        elif m in ("sw", "c.sw", "c.swsp", "sd", "c.sd", "c.sdsp"):
            continue
        elif rd is not None:
            regs.pop(rd, None)
            loaded.discard(rd)

    return {
        "ok": True,
        "load_base": f"0x{load_base:08x}",
        "gp": (f"0x{gp:08x}" if gp is not None else None),
        "targets": targets,
        "instructions": count,
        "hits": hits,
        "deref_unknown": deref_unknown,
        "methods": ["AUIPC+ADDI", "AUIPC+LW", "LUI+ADDI", "LUI+LW",
                    "GP+ADDI/LW", "compressed c.addi/c.add/c.mv/c.li/c.lw"],
        "limitations": [
            "one-register-at-a-time tracking; no memory model",
            "control flow clears tracked registers; unresolved edges are skipped",
            "zero hits does not prove there is no parser",
            "HiSilicon l.li/ldmia custom instructions are not decoded by this scanner",
        ],
    }


def test_riscv_xref() -> dict:
    """Known positive/negative tests for the RISC-V scanner."""
    import struct as _s

    def u32(w):
        return _s.pack("<I", w)

    def u16(w):
        return _s.pack("<H", w)

    lui_a0_8 = (8 << 12) | (10 << 7) | 0x37
    addi_a0_a0_4 = (4 << 20) | (10 << 15) | (0 << 12) | (10 << 7) | 0x13
    lw_a1_0_a0 = (0 << 20) | (10 << 15) | (2 << 12) | (11 << 7) | 0x03
    c_addi_a0_4 = 0x0511

    plain = u32(lui_a0_8) + u32(addi_a0_a0_4) + u32(lw_a1_0_a0)
    comp = u32(lui_a0_8) + u16(c_addi_a0_4) + u32(lw_a1_0_a0)
    # overwrite a0 before load: read must be 0x9000, not 0x8004
    overwrite = (u32(lui_a0_8) + u16(c_addi_a0_4)
                 + u32((9 << 12) | (10 << 7) | 0x37) + u32(lw_a1_0_a0))
    # unconditional jump clears tracked a0; c.addi after it must not form 0x8004
    branch = (u32(lui_a0_8) + u32(0x0080006F)  # jal zero, +8
              + u16(c_addi_a0_4) + u32(lw_a1_0_a0))
    # compressed c.li a1,0x10; c.addi a1,4; lw a0,0(a1) -> 0x14
    li_add = (u16(0x45C1) + u16(0x0591)
              + u32((0 << 20) | (11 << 15) | (2 << 12) | (10 << 7) | 0x03))
    # compressed c.mv a1,a0; lw a2,0(a1) -> 0x8000
    mv_code = (u32(lui_a0_8) + u16(0x85AA)
               + u32((0 << 20) | (11 << 15) | (2 << 12) | (12 << 7) | 0x03))
    # compressed c.li a0,8; c.li a1,4; c.add a0,a1; lw a2,0(a0) -> 0xc
    add_code = (u16(0x4521) + u16(0x4591) + u16(0x952E)
                + u32((0 << 20) | (10 << 15) | (2 << 12) | (12 << 7) | 0x03))
    # gp-relative: a1 = gp+4; lw a0,0(a1)
    gp_code = (u32((4 << 20) | (3 << 15) | (0 << 12) | (11 << 7) | 0x13)
               + u32((0 << 20) | (11 << 15) | (2 << 12) | (10 << 7) | 0x03))
    # nonzero runtime PC: auipc a0,0; addi a0,4; lw -> load_base+4
    auipc_code = (u32((0 << 12) | (10 << 7) | 0x17)
                  + u32((4 << 20) | (10 << 15) | (0 << 12) | (10 << 7) | 0x13)
                  + u32((0 << 20) | (10 << 15) | (2 << 12) | (11 << 7) | 0x03))
    # absolute RAM table read: lui a0,0x100; addi a0,0x440; lw a1,0(a0)
    ram_code = (u32((0x100 << 12) | (10 << 7) | 0x37)
                + u32((0x440 << 20) | (10 << 15) | (0 << 12) | (10 << 7) | 0x13)
                + u32((0 << 20) | (10 << 15) | (2 << 12) | (11 << 7) | 0x03))

    def targets(blob, lo=0x8000, hi=0x8008, gp=None, load_base=0):
        return [int(h["target"], 16) for h in
                scan_riscv_string_xrefs(blob, lo, hi, gp, load_base)["hits"]]

    plain_t = targets(plain)
    comp_t = targets(comp)
    over = scan_riscv_string_xrefs(overwrite, 0x8000, 0x9008)
    branch_hits = scan_riscv_string_xrefs(branch, 0x8000, 0x8008)["hits"]
    gp_t = targets(gp_code, 0x8000, 0x8008, 0x8000)
    li_t = targets(li_add, 0x10, 0x18)
    mv_t = targets(mv_code, 0x8000, 0x8008)
    add_t = targets(add_code, 0x08, 0x10)
    auipc_t = targets(auipc_code, 0x100000, 0x100008, load_base=0x100000)
    ram_t = targets(ram_code, 0x100440, 0x100448)
    deref_code = (ram_code + u32((0 << 20) | (11 << 15) | (2 << 12) | (12 << 7) | 0x03))
    deref_scan = scan_riscv_string_xrefs(deref_code, 0x100440, 0x100448)
    neg = scan_riscv_string_xrefs(comp, 0x9000, 0x9008)["hits"]

    return {
        "positive_auipc_addi_lw": (0x8004 in plain_t),
        "compressed_lui_c_addi_lw": (0x8004 in comp_t),
        "negative_wrong_range": len(neg) == 0,
        "register_overwrite_no_stale_read": (
            all(int(h["target"], 16) != 0x8004
                for h in over["hits"] if h["kind"] == "read")
        ),
        "branch_clears_state": all(
            int(h["target"], 16) != 0x8004 for h in branch_hits
        ),
        "gp_relative": (0x8004 in gp_t),
        "compressed_c_li_c_addi": (0x14 in li_t),
        "compressed_c_mv": (0x8000 in mv_t),
        "compressed_c_add": (0x0C in add_t),
        "nonzero_load_base_auipc": (0x100004 in auipc_t),
        "absolute_ram_table_read": (0x100440 in ram_t),
        "pointer_deref_unknown": len(deref_scan["deref_unknown"]) > 0,
        "hits": comp_t,
    }


def test_mips_resolver() -> dict:
    """Known positive/negative tests for the a0 resolver."""
    addiu_24 = (0x09 << 26) | (0 << 21) | (4 << 16) | 24
    addiu_m1 = (0x09 << 26) | (0 << 21) | (4 << 16) | 0xFFFF
    ori_ffff = (0x0D << 26) | (0 << 21) | (4 << 16) | 0xFFFF
    addu_a0_t0_zero = (0 << 26) | (8 << 21) | (0 << 16) | (4 << 11) | 0x21
    nop = 0
    plain = _resolve_a0_site([addiu_24, nop, nop], 1)
    delayed = _resolve_a0_site([addiu_24, nop, addu_a0_t0_zero], 1)
    return {
        "addiu_24": _a0_value(addiu_24) == 24,
        "addiu_minus1_signed": _a0_value(addiu_m1) == -1,
        "ori_ffff_zero_extended": _a0_value(ori_ffff) == 0xFFFF,
        "plain_24": plain[0] == 24 and plain[2] is False,
        "delay_override_unknown": (
            delayed[0] is None and delayed[2] is True
            and delayed[1] == "delay_slot_non_immediate"
        ),
    }

def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out-dir", default=str(HERE / "analysis"))
    ap.add_argument("--csv", default=str(HERE / "hi3861l_commands.csv"))
    ap.add_argument("--json", default=str(HERE / "hi3861l_static.json"))
    ap.add_argument("--force-check-failure", action="store_true",
                    help="deliberately fail a check and return nonzero (gate test)")
    args = ap.parse_args(argv)

    outdir = Path(args.out_dir)
    outdir.mkdir(parents=True, exist_ok=True)

    input_hashes_before = {
        "firmware": sha(FW.read_bytes()),
        "encoder": sha(ENCODER.read_bytes()),
    }
    fw = FW.read_bytes()
    enc = ENCODER.read_bytes()
    part = fw[PART_DATA_OFFSET:PART_DATA_OFFSET + PART_SIZE]
    parsed = image.parse(part)
    payload = part[image.PAYLOAD_OFFSET:image.PAYLOAD_OFFSET + image.PAYLOAD_LENGTH]
    nested = image.parse_lzma(payload)["data"]
    if nested is None:
        print("LZMA decode failed", file=sys.stderr)
        return 1
    body = nested[image.OUTER_HEADER_SIZE:]
    code = body[image.INNER_HEADER_SIZE:]

    # Inputs are read-only.  Never write firmware/encoder back to their source
    # paths; only derived artifacts under outdir are materialized.
    input_material = {
        "firmware": {"path": str(FW), "size": len(fw), "sha256": sha(fw),
                     "access": "read-only input"},
        "encoder": {"path": str(ENCODER), "size": len(enc), "sha256": sha(enc),
                    "access": "read-only input"},
        "partition_type99": {"path": "(in-memory)", "size": len(part),
                             "sha256": sha(part), "access": "derived in memory"},
    }
    outputs = {
        "payload_lzma": (outdir / "hi3861_payload.lzma", payload),
        "nested_container": (outdir / "hi3861_nested.bin", nested),
        "nested_body": (outdir / "hi3861_body.bin", body),
        "riscv_code": (outdir / "hi3861_code.bin", code),
    }
    material = dict(input_material)
    for name, (path, blob) in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
        material[name] = {"path": str(path), "size": len(blob),
                          "sha256": sha(blob), "access": "derived output"}

    host = host_table(enc)
    mcu = mcu_table(body)
    mcu_cmd = mcu_command_table(code)
    version_bytes = version_handler_bytes(code)
    rx = rx_table(enc)
    scanned = find_tx_callers(enc)
    base = 0x40D3C0
    mcu_xref = scan_riscv_string_xrefs(
        code,
        targets=[
            {"label": "mcu_strings_flash", "coordinate": "runtime",
             "lo": base + 0x85A00, "hi": base + 0x86A50},
            {"label": "descriptor_flash", "coordinate": "runtime",
             "lo": 0x4A0934, "hi": 0x4A0C1C},
            {"label": "descriptor_ram_alias", "coordinate": "runtime",
             "lo": 0x0DFE94, "hi": 0x0E017C},
        ],
        load_base=base,
        gp=0x11A9C0,
    )

    name_diff = []
    for i in range(min(len(host), len(mcu))):
        if host[i]["name"] != mcu[i]["name"]:
            name_diff.append({"index": i, "host": host[i]["name"],
                              "mcu": mcu[i]["name"]})

    # Regression: manual annotation vs binary-derived scan.  The CSV uses the
    # scan; the manual map is retained only to detect drift.
    caller_regression = []
    for idx, manual in TX_CALLERS.items():
        got = {int(x, 16) for x in scanned["by_index"].get(idx, [])}
        want = {int(x, 16) for x in manual}
        if got != want:
            caller_regression.append({"index": idx,
                                      "manual": sorted(want),
                                      "scanned": sorted(got)})

    rows = []
    for entry in host:
        i = entry["id"]
        mcu_name = mcu[i]["name"] if i < len(mcu) else ""
        mcu_entry = mcu_cmd[i] if i < len(mcu_cmd) else {}
        mcu_handler = mcu_entry.get("handler_runtime") or "null"
        mcu_handler_image = mcu_entry.get("handler_image_offset") or "null"
        sites = scanned["by_index"].get(i, [])
        if i >= RX_TABLE_ENTRIES:
            rx_conf = "out_of_range"
        elif i in (6, 20, 24, 31):
            rx_conf = "observed"
        elif i in (0, 1, 23, 35, 51):
            rx_conf = "partial"
        else:
            rx_conf = "unknown"
        notes = []
        if any(d["index"] == i for d in name_diff):
            notes.append("host/mcu name differs")
        if not sites:
            notes.append("no direct JAL/BAL with immediate a0")
        if mcu_handler == "null":
            notes.append("MCU descriptor handler is null")
        rows.append({
            "command_id": i,
            "host_name": entry["name"],
            "mcu_name": mcu_name,
            "name_match": "yes" if entry["name"] == mcu_name else "no",
            "host_tx_call_sites": ";".join(sites),
            "host_tx_evidence": ("direct JAL/BAL to 0x4d2dac; a0 immediate"
                                 if sites else
                                 "no direct JAL/BAL with immediate a0 (unresolved)"),
            "host_tx_confidence": "observed" if sites else "unresolved",
            "mcu_index": mcu_entry.get("mcu_index"),
            "mcu_handler": mcu_handler,
            "mcu_handler_image": mcu_handler_image,
            "mcu_handler_evidence": (f"MCU descriptor table image 0x93570 "
                                     f"entry {i} (index/name/handler)"),
            "mcu_handler_confidence": "observed" if mcu_handler != "null" else "null",
            "rx_type": (i if i in RX_HANDLERS else
                        ("default" if i < RX_TABLE_ENTRIES else "out_of_range")),
            "rx_handler": (RX_HANDLERS.get(i, f"0x{RX_DEFAULT:08x}")
                           if i < RX_TABLE_ENTRIES else "none"),
            "rx_fields": FIELDS.get(i, "unknown"),
            "rx_evidence": ((f"jump table 0x{RX_TABLE_VADDR:x}[{i}] -> "
                             f"{RX_HANDLERS.get(i, f'0x{RX_DEFAULT:08x}')}"
                             if i in RX_HANDLERS else
                             f"jump table 0x{RX_TABLE_VADDR:x}[{i}] -> default")
                            if i < RX_TABLE_ENTRIES else
                            f"no RX entry: table has {RX_TABLE_ENTRIES} entries (0..57)"),
            "rx_confidence": rx_conf,
            "host_destination": DEST.get(i, ""),
            "notes": "; ".join(notes),
        })
    with open(args.csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    mips_tests = test_mips_resolver()
    riscv_tests = test_riscv_xref()
    mips_bools = {k: bool(v) for k, v in mips_tests.items() if isinstance(v, bool)}
    riscv_bools = {k: bool(v) for k, v in riscv_tests.items() if isinstance(v, bool)}
    checks = {
        "mips_resolver_tests": all(mips_bools.values()),
        "riscv_xref_tests": all(riscv_bools.values()),
        "mcu_descriptor_62": len(mcu_cmd) == 62,
        "version_handler_0xea42": (
            len(mcu_cmd) > 24 and mcu_cmd[24]["handler_image_offset"] == "0xea42"
        ),
        "version_handler_bytes": all(version_bytes.values()),
        "version_constants_10_104_166": (
            version_bytes["major_10"] and version_bytes["minor_104"]
            and version_bytes["patch_166"]
        ),
        "version_payload_len_4": (
            version_bytes["len_4"] and version_bytes["buffer_sp8"]
        ),
        "mcu_index_equals_host_index": all(
            mcu_cmd[i]["mcu_index"] == i for i in range(min(61, len(mcu_cmd)))
        ),
        "name_diff_is_single_index_38": (
            len(name_diff) == 1 and name_diff[0]["index"] == 38
        ),
        "tx_index_0_maps_to_0x4c705c": (
            scanned["by_index"].get(0) == ["0x004c705c"]
        ),
        "tx_index_24_maps_to_0x4c7110": (
            scanned["by_index"].get(24) == ["0x004c7110"]
        ),
        "host_table_delta_0x410000": (
            HOST_TABLE_VADDR - HOST_TABLE_FILE == 0x410000
        ),
        "bltz_is_not_a_call": (
            scanned["branch_stats"]["bltz"] > 0
            and all(s["kind"] in ("jal", "bal") for s in scanned["sites"])
        ),
        "no_unresolved_direct_sites": (
            scanned["stats"]["unresolved_sites"] == 0
        ),
        "input_hashes_unchanged": (
            sha(FW.read_bytes()) == input_hashes_before["firmware"]
            and sha(ENCODER.read_bytes()) == input_hashes_before["encoder"]
        ),
    }
    for k, v in mips_bools.items():
        checks[f"mips_{k}"] = v
    for k, v in riscv_bools.items():
        checks[f"riscv_{k}"] = v
    if args.force_check_failure:
        checks["forced_failure"] = False

    summary = {
        "material": material,
        "checks": checks,
        "tests": {"mips": mips_tests, "riscv": riscv_tests,
                  "version_handler_bytes": version_bytes},
        "container": parsed,
        "address_checks": {
            "host_table_file": f"0x{HOST_TABLE_FILE:x}",
            "host_table_vaddr": f"0x{HOST_TABLE_VADDR:x}",
            "host_table_delta": f"0x{HOST_TABLE_VADDR - HOST_TABLE_FILE:x}",
            "host_table_delta_ok": (HOST_TABLE_VADDR - HOST_TABLE_FILE) == 0x410000,
            "rx_table_vaddr": f"0x{RX_TABLE_VADDR:x}",
            "rx_table_delta": f"0x{RX_TABLE_VADDR - (RX_TABLE_VADDR - 0x400000):x}",
            "rx_table_delta_ok": (RX_TABLE_VADDR - (RX_TABLE_VADDR - 0x400000)) == 0x400000,
            "gp": "0x8d91e0",
            "table_minus_gp": f"0x{(HOST_TABLE_VADDR - 0x8d91e0) & 0xffffffff:x}",
            "table_minus_gp_signed": HOST_TABLE_VADDR - 0x8d91e0,
            "outside_signed16": abs(HOST_TABLE_VADDR - 0x8d91e0) > 0x8000,
        },
        "name_comparison": {
            "host_count": len(host),
            "mcu_count": len(mcu),
            "first_61_same": 61 - len(name_diff),
            "differences": name_diff,
            "policy": "no aliasing: host and MCU strings are compared literally",
        },
        "host_table": host,
        "mcu_table": mcu,
        "mcu_command_table": mcu_cmd,
        "version_handler": {
            "image_offset": "0xea42",
            "runtime": "0x41be02",
            "mcu_index": 24,
            "version": "10.104.166",
            "version_bytes": ["0x0a", "0x68", "0xa6"],
            "payload_bytes": 4,
            "type_byte": "24 (L2: descriptor index via 0x41ca12; no runtime capture)",
        },
        "rx_table": rx,
        "tx_scan": scanned,
        "mcu_xref": mcu_xref,
        "manual_vs_scan": {
            "caller_regression": caller_regression,
            "note": "CSV uses tx_scan, not the manual map",
        },
        "transport": {
            "socket": "socket(AF_NETLINK=0x10, SOCK_RAW=3, 0x1c=28)",
            "bind": "sockaddr_nl family=0x10, pid=0x44c; 12 bytes",
            "send": "sendto(fd, pkt, len+0x10, 0, &sockaddr_nl, 12)",
            "tx_prefix": "16-byte netlink header: u32 len+0x10 at +0; u32 0x44c at +0xc; +4..+0xb observed uninitialised in this wrapper",
            "rx": "recvfrom(fd, buf, 0x180, 0x100, ...); callback(buf+0x10, len-0x10)",
            "evidence": "encoder 0x4d39dc, 0x4d3c80, 0x4d37b0; GOT symbols sendto/recvfrom/socket/bind",
        },
        "riscv_layout": {
            "image_base": "0x40d3c0 (accepted by memmap; see hi3861l_memmap.py)",
            "image_start_body_offset": "0x140",
            "reset_vector_image_offset": "0x0",
            "reset_target_image_offset": "0x4e006",
            "startup_body_offset": "0x4e146",
            "gp": "0x0011a9c0",
            "sp": "0x001195c0",
            "mtvec": "0x000dc405",
            "data_copy": {
                "source_image": "0x943a0",
                "source_runtime": "0x4a1760",
                "dest_runtime": "0x11d7e0",
                "size": "0x6e8",
                "end": "0x94a88",
                "note": "end equals nested body header +0x30",
            },
            "bss_clear": [
                "0x11a9c0..0x11d7b4",
                "0x11dee0..0x11dfb0",
                "0x0dc000..0x0dc400",
                "0x0e0cc0..0x0ed9a0",
            ],
            "isa": "RV32, little-endian, C extension, machine-mode CSRs",
        },
        "command_chains": [
            {"name": "cmd_get_wifi_version", "tx": "0x4c7110",
             "mcu_index": 24, "mcu_handler_image": "0xea42",
             "mcu_handler_runtime": "0x41be02",
             "rx_type": 24, "rx_handler": "0x4d290c",
             "fields": "type 24 + u8 major,u8 minor,u8 patch (>=4 bytes)",
             "dest": "0x9647ec -> *(0x8d1d44)+0x44",
             "status": "MCU handler located; response construction candidate"},
            {"name": "cmd_get_wakeup_reason", "tx": "0x4c70d4",
             "mcu_index": 20, "mcu_handler_image": "0xe8ce",
             "mcu_handler_runtime": "0x41bc8e",
             "rx_type": 20, "rx_handler": "0x4d2848",
             "fields": "u8 reason", "dest": "0x8ca0b8",
             "status": "MCU handler located; response construction not fully decoded"},
            {"name": "cmd_get_reset_flag", "tx": "0x4c7298",
             "mcu_index": 31, "mcu_handler_image": "0xeacc",
             "mcu_handler_runtime": "0x41be8c",
             "rx_type": 31, "rx_handler": "0x4d2a04",
             "fields": "u8 reset_flag", "dest": "0x8ca0b9",
             "status": "MCU handler located; response construction not fully decoded"},
        ],
        "provenance": {
            "binary_derived": [
                "container/LZMA/nested hashes and sizes",
                "host 61-entry table and MCU 62-name table",
                "TX direct JAL/BAL scan and branch statistics",
                "RX 58-entry jump table",
                "netlink socket/sendto/recvfrom framing",
                "hichannel.ko netlink 28 callback, 64-byte HCC, SDIO transfer list",
            ],
            "manual_annotations": [
                "RX field names and destination globals",
                "command-chain caller addresses",
                "type from dispatcher index; payload L2 under explicit helper ABI assumptions",
            ],
            "assumptions": [
                "Dispatcher 0x41c93e located; name-helper identity and ABI are assumptions; see dispatcher_evidence.json",
                "netlink header +0x04..+0x0b semantics",
                "MCU load base 0x40d3c0 accepted by layout constraints, not a bootloader log",
            ],
        },
        "csv": args.csv,
        "coordinate_systems": {
            "file_offset": "byte offset in firmware .bin or encoder ELF file",
            "partition_offset": "offset from type=99 partition data start (file 0x6f2068)",
            "body_offset": "offset from nested body start (nested 0x280)",
            "image_offset": "offset from body 0x140; runtime = load_base(0x40d3c0) + image_offset; not a raw .bin offset",
            "nested_offset": "image_offset + 0x3c0",
            "body_offset": "image_offset + 0x140",
            "vaddr": "encoder virtual address from ELF program headers; second LOAD uses p_vaddr - p_offset = 0x410000",
        },
    }
    Path(args.json).write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                              encoding="utf-8")
    print(f"host commands: {len(host)}  mcu names: {len(mcu)}  rx types: {len(rx)}")
    print(f"tx call sites scanned: {scanned['stats']['direct_call_sites']} "
          f"resolved: {scanned['stats']['resolved_sites']} "
          f"indices: {sorted(scanned['by_index'])}")
    print(f"mcu xref hits: {len(mcu_xref.get('hits', []))} "
          f"(instructions={mcu_xref.get('instructions')})")
    print(f"checks: {checks}")
    print(f"csv: {args.csv}")
    print(f"json: {args.json}")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
