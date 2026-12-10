#!/usr/bin/env python3
"""Disassemble encoder functions and annotate every string reference inline.

MIPS has no PC-relative string addressing: the compiler materialises an address
with a `lui`/`addiu` pair, so a plain disassembly shows `lui $v0, 0x72` /
`addiu $a1, $v0, -0xe68` and the reader has to do the arithmetic and then go
look the address up. That is where most of the time goes when working through
this binary, so this tool does both steps.

Usage:
    ./annotate.py 0x4b68e0 60          # disassemble 60 instructions
    ./annotate.py 0x4b68e0 60 --follow # also follow direct jal targets, one level
"""
import argparse
import struct
import sys
from pathlib import Path

from capstone import Cs, CS_ARCH_MIPS, CS_MODE_MIPS32, CS_MODE_LITTLE_ENDIAN

BIN = Path(__file__).resolve().parent / "rootfs_extract" / "usr" / "bin" / "encoder"
DATA = BIN.read_bytes()
#: ELF LOAD segments: text 0x400000..0x882230 at offset 0, data after at 0x892230.
SEGS = ((0x400000, 0x0, 0x482230), (0x892230, 0x482230, 0xd6614))


def foff(vaddr: int):
    for va, off, size in SEGS:
        if va <= vaddr < va + size:
            return off + (vaddr - va)
    return None


def cstr(vaddr: int, limit: int = 96):
    o = foff(vaddr)
    if o is None:
        return None
    end = DATA.find(b"\x00", o)
    if end < 0 or end - o > limit:
        return None
    raw = DATA[o:end]
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def looks_like_addr(v: int) -> bool:
    return foff(v) is not None


def disasm(start: int, count: int):
    md = Cs(CS_ARCH_MIPS, CS_MODE_MIPS32 | CS_MODE_LITTLE_ENDIAN)
    code = DATA[foff(start):foff(start) + count * 4]
    insns = list(md.disasm(code, start))

    # Track lui values per register so the matching addiu can be resolved.
    # Parsed from op_str rather than operands: capstone needs detail mode for
    # operands, and enabling it costs more than this needs.
    hi = {}
    for i in insns:
        note = ""
        parts = [p.strip() for p in i.op_str.split(",")]
        if i.mnemonic == "lui" and len(parts) == 2:
            try:
                hi[parts[0]] = int(parts[1], 16) << 16
            except Exception:
                pass
        elif i.mnemonic in ("addiu", "ori", "addi") and len(parts) == 3:
            dst, src, imm_s = parts
            if src in hi:
                try:
                    imm = int(imm_s, 16) if not imm_s.startswith("-") else -int(imm_s[1:], 16)
                except Exception:
                    imm = None
                if imm is not None:
                    if imm >= 0x8000:
                        imm -= 0x10000
                    addr = (hi[src] + imm) & 0xffffffff
                    if looks_like_addr(addr):
                        s = cstr(addr)
                        note = f"   ; 0x{addr:06x}"
                        note += f' "{s}"' if s else "  (binary/unknown)"
        elif i.mnemonic == "jal":
            try:
                tgt = int(i.op_str, 16)
                note = f"   ; -> 0x{tgt:06x}"
            except Exception:
                pass
        print(f"  0x{i.address:08x}  {i.mnemonic:8} {i.op_str}{note}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("start")
    ap.add_argument("count", nargs="?", type=int, default=60)
    a = ap.parse_args()
    print(f"=== 0x{int(a.start, 16):08x} ({a.count} instructions) ===")
    disasm(int(a.start, 16), a.count)
