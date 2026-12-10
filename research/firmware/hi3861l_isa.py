#!/usr/bin/env python3
"""Small, auditable decoder for the Hi3861L / Huawei HCC RISC-V extensions.

The target image uses standard RV32IMC plus four Huawei/HiSilicon custom
instructions that matter for this investigation:

  * 48-bit ``l.li`` (load long immediate)
  * 16-bit ``c.lbu`` / ``c.sb`` / ``c.lhu`` / ``c.sh``
  * 16-bit ``c.push`` / ``c.pop`` / ``c.popret``

Encoding source (public, commit-pinned):
  https://github.com/riscvarchive/riscv-code-size-reduction
  commit cf3de021544e7c7458342b7161ae03f74abfe911
  existing_extensions/Huawei Custom Extension/riscv_LLI_extension.rst
  existing_extensions/Huawei Custom Extension/riscv_ldst_bh_extension.rst
  existing_extensions/Huawei Custom Extension/riscv_push_pop_extension.rst

This is deliberately not a replacement for a vendor objdump.  It decodes only
the documented encodings above; every other instruction is delegated to
Capstone 5.x, and an undecodable word is retained as an explicit unknown.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

REGS = [
    "zero", "ra", "sp", "gp", "tp", "t0", "t1", "t2",
    "s0", "s1", "a0", "a1", "a2", "a3", "a4", "a5",
    "a6", "a7", "s2", "s3", "s4", "s5", "s6", "s7",
    "s8", "s9", "s10", "s11", "t3", "t4", "t5", "t6",
]
REG_ALIASES = {f"x{i}": name for i, name in enumerate(REGS)}
LLI_OPCODE = 0x1F
LLI_TOP4 = 0x0

ISA_SOURCE = {
    "repository": "https://github.com/riscvarchive/riscv-code-size-reduction",
    "commit": "cf3de021544e7c7458342b7161ae03f74abfe911",
    "documents": {
        "lli": {
            "path": "existing_extensions/Huawei Custom Extension/riscv_LLI_extension.rst",
            "sha256": "5d856785344d70a266d46926c92559af584af01654dd55c42176ebc63aea76e6",
        },
        "ldst_bh": {
            "path": "existing_extensions/Huawei Custom Extension/riscv_ldst_bh_extension.rst",
            "sha256": "a2a2b3cbbf07d0696a83945cd48226a155445dbad13c4e5b789c8e2d6203b459",
        },
        "push_pop": {
            "path": "existing_extensions/Huawei Custom Extension/riscv_push_pop_extension.rst",
            "sha256": "cb7f5403c1eab9f0acaae302c581c819b57d9963db24105522b4a28de2528db5",
        },
    },
}

PUSH_POP_REGS = {
    0: [],
    1: ["ra"],
    2: ["ra", "s0"],
    3: ["ra", "s0", "s1"],
    4: ["ra", "s0", "s1", "s2"],
    5: ["ra", "s0", "s1", "s2", "s3"],
    6: ["ra", "s0", "s1", "s2", "s3", "s4"],
    7: ["ra", "s0", "s1", "s2", "s3", "s4", "s5"],
    8: ["ra", "s0", "s1", "s2", "s3", "s4", "s5", "s6"],
    9: ["ra", "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7"],
    10: ["ra", "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8"],
    11: ["ra", "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9"],
    12: ["ra", "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10"],
    13: ["ra", "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11"],
    14: ["ra", "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11", "a0"],
    15: ["ra", "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11", "a0", "a1"],
}


def sha256_bytes(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def sha256_file(path: str | Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def _s32(value: int) -> int:
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


def lli_decode(blob: bytes, off: int = 0) -> dict | None:
    """Decode the documented 48-bit Huawei ``l.li`` encoding.

    Bits 6:0 = 0011111, bits 15:12 = 0000, bits 11:7 = rd,
    bits 47:16 = imm[31:0].  Returns None if the six bytes are not l.li.
    """
    if off < 0 or off + 6 > len(blob):
        return None
    raw = blob[off:off + 6]
    word = int.from_bytes(raw, "little")
    if (word & 0x7F) != LLI_OPCODE:
        return None
    if ((word >> 12) & 0xF) != LLI_TOP4:
        return None
    rd = (word >> 7) & 0x1F
    imm = (word >> 16) & 0xFFFFFFFF
    return {
        "kind": "lli",
        "length": 6,
        "bytes": raw.hex(),
        "word": f"0x{word:012x}",
        "opcode": "0x1f",
        "rd": rd,
        "rd_name": REGS[rd],
        "imm": imm,
        "imm_hex": f"0x{imm:08x}",
        "imm_signed": _s32(imm),
        "text": f"l.li {REGS[rd]}, 0x{imm:08x}",
        "source": "Huawei LLI extension, commit-pinned spec",
        "unknown": False,
    }


def custom16_decode(half: int) -> dict | None:
    """Decode the documented 16-bit Huawei load/store and push/pop forms.

    The 16-bit load/store forms intentionally occupy encodings that are C.FLD/
    C.FSD/C.FLDSP/C.FSDSP in the D extension.  The target is RV32IMC, so those
    D encodings are unavailable and the Huawei meanings apply.
    """
    half &= 0xFFFF
    top = (half >> 13) & 0x7
    low = half & 0x3
    rs1p = 8 + ((half >> 7) & 0x7)
    rdp = 8 + ((half >> 2) & 0x7)

    # C.LBU / C.SB (uimm[0,4:3] in bits 12:10, uimm[2:1] in bits 6:5)
    if top == 0b001 and low == 0:
        uimm = ((half >> 12) & 1) | (((half >> 10) & 0x3) << 3) | (((half >> 5) & 0x3) << 1)
        return {
            "kind": "custom16",
            "length": 2,
            "bytes": half.to_bytes(2, "little").hex(),
            "mnemonic": "c.lbu",
            "rd": rdp,
            "rd_name": REGS[rdp],
            "rs1": rs1p,
            "rs1_name": REGS[rs1p],
            "uimm": uimm,
            "text": f"c.lbu {REGS[rdp]}, {uimm}({REGS[rs1p]})",
            "semantics": "zero_extend(load_u8(rs1+uimm))",
            "source": "Huawei C.LBU extension, commit-pinned spec",
            "unknown": False,
        }
    # C.LHU / C.SH (uimm[5:3] in bits 12:10, uimm[2:1] in bits 6:5)
    if top == 0b001 and low == 2:
        uimm = (((half >> 10) & 0x7) << 3) | (((half >> 5) & 0x3) << 1)
        return {
            "kind": "custom16",
            "length": 2,
            "bytes": half.to_bytes(2, "little").hex(),
            "mnemonic": "c.lhu",
            "rd": rdp,
            "rd_name": REGS[rdp],
            "rs1": rs1p,
            "rs1_name": REGS[rs1p],
            "uimm": uimm,
            "text": f"c.lhu {REGS[rdp]}, {uimm}({REGS[rs1p]})",
            "semantics": "zero_extend(load_u16(rs1+uimm)); uimm[0]=0",
            "source": "Huawei C.LHU extension, commit-pinned spec",
            "unknown": False,
        }
    if top == 0b101 and low == 0:
        uimm = ((half >> 12) & 1) | (((half >> 10) & 0x3) << 3) | (((half >> 5) & 0x3) << 1)
        return {
            "kind": "custom16",
            "length": 2,
            "bytes": half.to_bytes(2, "little").hex(),
            "mnemonic": "c.sb",
            "rs2": rdp,
            "rs2_name": REGS[rdp],
            "rs1": rs1p,
            "rs1_name": REGS[rs1p],
            "uimm": uimm,
            "text": f"c.sb {REGS[rdp]}, {uimm}({REGS[rs1p]})",
            "semantics": "store_u8(rs1+uimm, rs2[7:0])",
            "source": "Huawei C.SB extension, commit-pinned spec",
            "unknown": False,
        }
    if top == 0b101 and low == 2:
        uimm = (((half >> 10) & 0x7) << 3) | (((half >> 5) & 0x3) << 1)
        return {
            "kind": "custom16",
            "length": 2,
            "bytes": half.to_bytes(2, "little").hex(),
            "mnemonic": "c.sh",
            "rs2": rdp,
            "rs2_name": REGS[rdp],
            "rs1": rs1p,
            "rs1_name": REGS[rs1p],
            "uimm": uimm,
            "text": f"c.sh {REGS[rdp]}, {uimm}({REGS[rs1p]})",
            "semantics": "store_u16(rs1+uimm, rs2[15:0]); uimm[0]=0",
            "source": "Huawei C.SH extension, commit-pinned spec",
            "unknown": False,
        }

    # C.PUSH / C.POP / C.POPRET: bits 15:13=100, bits 1:0=00,
    # bits 3:2 = 0 pop, 1 popret, 2 push.
    if top == 0b100 and low == 0:
        op = (half >> 2) & 0x3
        if op in (0, 1, 2):
            rcount = (half >> 4) & 0xF
            if rcount == 0:
                return {"kind": "reserved", "length": 2, "bytes": half.to_bytes(2, "little").hex(),
                        "mnemonic": ".reserved", "text": ".reserved push/pop rcount=0", "unknown": True}
            sp16 = (half >> 8) & 0x1F
            regs = PUSH_POP_REGS.get(rcount, [])
            blocks = (rcount + 3) // 4
            adjust = 16 * (blocks + sp16)
            name = {0: "c.pop", 1: "c.popret", 2: "c.push"}[op]
            return {
                "kind": "custom16",
                "length": 2,
                "bytes": half.to_bytes(2, "little").hex(),
                "mnemonic": name,
                "rcount": rcount,
                "sp16": sp16,
                "regs": regs,
                "stack_adjust": adjust,
                "text": f"{name} {regs} sp16={sp16} stack_adjust={adjust}",
                "semantics": "documented Huawei push/pop/popret; exact save order is specified in the source document",
                "source": "Huawei C.PUSH/C.POP/C.POPRET extension, commit-pinned spec",
                "unknown": False,
            }
    return None


@dataclass
class DecodeContext:
    blob: bytes
    base: int
    md: object

    @classmethod
    def create(cls, blob: bytes, base: int) -> "DecodeContext":
        try:
            from capstone import Cs, CS_ARCH_RISCV, CS_MODE_RISCV32, CS_MODE_RISCVC
        except Exception as exc:  # pragma: no cover
            raise RuntimeError(f"capstone unavailable: {exc}") from exc
        md = Cs(CS_ARCH_RISCV, CS_MODE_RISCV32 | CS_MODE_RISCVC)
        md.detail = True
        return cls(blob=blob, base=base, md=md)


def decode_one(ctx: DecodeContext, off: int) -> dict:
    """Decode exactly one instruction at image offset ``off``.

    The returned record always contains ``length``, ``bytes``, ``addr`` and
    ``unknown``.  Unknown lengths are retained rather than silently skipped.
    """
    if off < 0 or off >= len(ctx.blob):
        raise IndexError(off)
    addr = ctx.base + off

    lli = lli_decode(ctx.blob, off)
    if lli is not None:
        lli["addr"] = addr
        lli["image_offset"] = off
        lli["written_regs"] = [lli["rd_name"]]
        return lli

    half = int.from_bytes(ctx.blob[off:off + 2].ljust(2, b"\x00"), "little")
    custom = custom16_decode(half)
    if custom is not None:
        custom["addr"] = addr
        custom["image_offset"] = off
        return custom

    if (half & 0x3) != 0x3:
        n = 2
    else:
        # RISC-V length encoding: low bits 11 and bits 4:2 == 111 means >=48.
        if ((half >> 2) & 0x7) == 0x7:
            n = 6
        else:
            n = 4
    raw = ctx.blob[off:off + n]
    if len(raw) < n:
        return {
            "kind": "truncated", "length": len(raw), "bytes": raw.hex(),
            "addr": addr, "image_offset": off, "text": ".truncated",
            "unknown": True, "mnemonic": ".truncated",
        }
    insns = list(ctx.md.disasm(raw, addr))
    if not insns:
        return {
            "kind": "unknown", "length": n, "bytes": raw.hex(),
            "addr": addr, "image_offset": off,
            "text": f".{n}byte 0x{int.from_bytes(raw, 'little'):0{n*2}x}",
            "unknown": True, "mnemonic": f".{n}byte",
        }
    insn = insns[0]
    # capstone can report a shorter/longer size than our length probe; retain
    # the probe length only when it matches, else trust capstone for the next
    # instruction boundary.
    length = insn.size
    out = {
        "kind": "std",
        "length": length,
        "bytes": raw[:length].hex(),
        "addr": addr,
        "image_offset": off,
        "mnemonic": insn.mnemonic,
        "op_str": insn.op_str,
        "text": f"{insn.mnemonic} {insn.op_str}".strip(),
        "unknown": False,
        "groups": [insn.group_name(g) for g in insn.groups],
        "_operands": [
            {"type": {1: "reg", 2: "imm", 3: "mem"}.get(o.type, str(o.type)),
             "reg": getattr(o, "reg", None), "imm": getattr(o, "imm", None)}
            for o in insn.operands
        ],
    }
    try:
        out["written_regs"] = [insn.reg_name(o.reg) for o in insn.operands
                               if o.type == 1 and o.access & 2]
    except Exception:
        out["written_regs"] = []
    return out


def disassemble(blob: bytes, start: int, end: int, base: int) -> list[dict]:
    """Linear disassembly in image coordinates; stops at the exact end."""
    if not (0 <= start <= end <= len(blob)):
        raise ValueError((start, end, len(blob)))
    ctx = DecodeContext.create(blob, base)
    out = []
    off = start
    while off < end:
        ins = decode_one(ctx, off)
        if off + ins["length"] > end:
            ins = {
                "kind": "truncated", "length": end - off,
                "bytes": blob[off:end].hex(), "addr": base + off,
                "image_offset": off, "text": ".truncated",
                "unknown": True, "mnemonic": ".truncated",
            }
            out.append(ins)
            break
        out.append(ins)
        off += ins["length"]
    return out


def _branch_target(ins: dict) -> int | None:
    if ins.get("unknown"):
        return None
    m = ins.get("mnemonic", "")
    if m in ("jal", "j", "c.j", "c.jal", "call", "tail") or m in ("c.beqz", "c.bnez") or m.startswith("b"):
        # Capstone reports branch/jal immediates as PC-relative displacements.
        # Recover the absolute target from the last IMM operand; jalr has no
        # static target and is deliberately left None.
        if ins.get("_operands"):
            last = ins["_operands"][-1]
            if last.get("type") == "imm" and last.get("imm") is not None:
                return (ins["addr"] + last["imm"]) & 0xFFFFFFFF
    return None


def split_basic_blocks(insns: list[dict], start_addr: int, end_addr: int) -> list[dict]:
    """Split a linear region at branch/call/jump targets and fallthroughs.

    This is a display/evidence aid, not a claim of complete CFG recovery.
    Calls are treated as block terminators so that callee effects are visible.
    """
    if not insns:
        return []
    leaders = {start_addr}
    for ins in insns:
        m = ins.get("mnemonic", "")
        nxt = ins["addr"] + ins["length"]
        if m in ("jal", "c.jal", "j", "c.j", "ret", "c.jr", "c.jalr", "jalr") or m in ("c.beqz", "c.bnez") or m.startswith("b"):
            leaders.add(nxt)
            t = _branch_target(ins)
            if t is not None and start_addr <= t < end_addr:
                leaders.add(t)
    leaders = sorted(a for a in leaders if start_addr <= a < end_addr)
    blocks = []
    for i, leader in enumerate(leaders):
        limit = leaders[i + 1] if i + 1 < len(leaders) else end_addr
        body = [x for x in insns if leader <= x["addr"] < limit]
        if not body:
            continue
        term = body[-1]
        succ = []
        t = _branch_target(term)
        if t is not None:
            succ.append(t)
        m = term.get("mnemonic", "")
        if m not in ("ret", "c.jr", "c.j", "j", "tail"):
            nxt = term["addr"] + term["length"]
            if nxt < end_addr:
                succ.append(nxt)
        blocks.append({
            "start": leader,
            "end": limit,
            "instructions": [x["addr"] for x in body],
            "terminator": term["text"],
            "successors": succ,
        })
    return blocks


def public_insn(ins: dict) -> dict:
    """Drop decoder-internal fields from an instruction record."""
    return {k: v for k, v in ins.items() if not k.startswith("_") and k != "written_regs"}


def dump_json(insns: Iterable[dict]) -> str:
    return json.dumps(list(insns), indent=2, ensure_ascii=False)


def self_test() -> dict:
    """Regression vectors taken from the target bytes and the public spec."""
    code = (Path(__file__).resolve().parent / "analysis/hi3861_code.bin").read_bytes()
    samples = {
        "ea68": ("1f0520334900", 10, 0x493320),
        "ea76": ("9f0820334900", 17, 0x493320),
        "ea98": ("9f0664304900", 13, 0x493064),
        "eaa2": ("1f05ac314900", 10, 0x4931ac),
    }
    checks = {}
    for off_s, (want_bytes, want_rd, want_imm) in samples.items():
        off = int(off_s, 16)
        assert code[off:off + 6].hex() == want_bytes
        got = lli_decode(code, off)
        checks[f"lli_{off_s}"] = bool(
            got and got["bytes"] == want_bytes and got["rd"] == want_rd
            and got["imm"] == want_imm and got["length"] == 6
        )
    # c.lbu a4,0(a5) at image 0xf634, bytes 98 23.
    got = custom16_decode(0x2398)
    checks["c_lbu_2398"] = bool(
        got and got["mnemonic"] == "c.lbu" and got["rd_name"] == "a4"
        and got["rs1_name"] == "a5" and got["uimm"] == 0
    )
    # c.sb a4,0(a5) is the store counterpart, bytes 0xA398.
    got = custom16_decode(0xA398)
    checks["c_sb_a398"] = bool(
        got and got["mnemonic"] == "c.sb" and got["rs2_name"] == "a4"
        and got["rs1_name"] == "a5" and got["uimm"] == 0
    )
    # A 32-bit standard instruction must not be mistaken for l.li.
    ctx = DecodeContext.create(code, 0x40D3C0)
    addi = decode_one(ctx, 0xEA60)
    checks["std_addi_ea60"] = bool(
        addi and addi["kind"] == "std" and addi["mnemonic"] == "addi"
        and addi["length"] == 4 and addi["text"] == "addi a1, zero, 0x2f"
    )
    return checks


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--code", default=str(Path(__file__).resolve().parent / "analysis/hi3861_code.bin"))
    ap.add_argument("--base", type=lambda x: int(x, 0), default=0x40D3C0)
    ap.add_argument("--start", type=lambda x: int(x, 0), default=0)
    ap.add_argument("--end", type=lambda x: int(x, 0), default=0)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.self_test:
        checks = self_test()
        print(json.dumps(checks, indent=2))
        return 0 if all(checks.values()) else 1
    code = Path(args.code).read_bytes()
    if args.end <= args.start:
        args.end = len(code)
    ins = disassemble(code, args.start, args.end, args.base)
    if args.json:
        print(dump_json(ins))
    else:
        for x in ins:
            print(f'{x["addr"]:08x} {x["bytes"]:12s} {x["text"]}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
