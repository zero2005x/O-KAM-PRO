#!/usr/bin/env python3
"""Variable-load-base startup trace for the Hi3861L RISC-V image.

The image is a decompressed artifact.  Its offset is NOT a raw-firmware file
offset; nested offset = image + 0x3c0, body offset = image + 0x140.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODE = HERE / "analysis/hi3861_code.bin"
OUT = HERE / "hi3861l_memmap.json"
RAM = (0x000D8000, 0x0011E000)
DEFAULT_BASE = 0x40D3C0
CANDIDATES = [0x0, 0x400000, 0x410000, DEFAULT_BASE,
              0x40D3BC, 0x40D3C4, 0x40D400]


def s32(v: int) -> int:
    return v - 0x100000000 if v & 0x80000000 else v


def trace(code: bytes, base: int) -> dict:
    from capstone import Cs, CS_ARCH_RISCV, CS_MODE_RISCV32, CS_MODE_RISCVC

    md = Cs(CS_ARCH_RISCV, CS_MODE_RISCV32 | CS_MODE_RISCVC)
    md.detail = True
    regs: dict[str, int] = {"zero": 0}
    snap: dict[int, dict] = {}

    def rn(insn, i):
        return insn.reg_name(insn.operands[i].reg) if len(insn.operands) > i and insn.operands[i].type == 1 else None

    def im(insn, i):
        return insn.operands[i].imm if len(insn.operands) > i and insn.operands[i].type == 2 else None

    def get(r):
        return regs.get(r) if r else None

    for insn in md.disasm(code[0x4E000:0x4E280], base + 0x4E000):
        pc = insn.address
        off = pc - base
        ops = insn.operands
        m = insn.mnemonic
        if off in (0x4E01C, 0x4E02C, 0x4E034, 0x4E16A, 0x4E186, 0x4E1C8,
                   0x4E1E4, 0x4E1A6, 0x4E204, 0x4E22E, 0x4E258):
            snap[off] = {"t0": get("t0"), "t1": get("t1"), "t2": get("t2"),
                         "gp": get("gp"), "sp": get("sp")}
        rd = rn(insn, 0)
        if m == "auipc" and rd:
            regs[rd] = (pc + (im(insn, 1) << 12)) & 0xFFFFFFFF
        elif m in ("lui", "c.lui") and rd:
            regs[rd] = (im(insn, 1) << 12) & 0xFFFFFFFF
        elif m in ("c.li", "li") and rd and len(ops) >= 2:
            regs[rd] = im(insn, 1) & 0xFFFFFFFF
        elif m in ("c.mv", "mv") and rd and len(ops) >= 2:
            rs = rn(insn, 1)
            if rs in regs:
                regs[rd] = regs[rs]
            else:
                regs.pop(rd, None)
        elif m in ("addi", "c.addi"):
            if len(ops) >= 3:
                rs, imm = rn(insn, 1), im(insn, 2)
                if rs == "zero" and imm is not None:
                    regs[rd] = imm & 0xFFFFFFFF
                elif rs in regs and imm is not None:
                    regs[rd] = (regs[rs] + imm) & 0xFFFFFFFF
                else:
                    regs.pop(rd, None)
            elif len(ops) == 2 and rd:
                imm = im(insn, 1)
                if rd in regs and imm is not None:
                    regs[rd] = (regs[rd] + imm) & 0xFFFFFFFF
                else:
                    regs.pop(rd, None)
        elif m in ("add", "c.add"):
            if len(ops) >= 3:
                rs, rt = rn(insn, 1), rn(insn, 2)
            else:
                rs, rt = rd, rn(insn, 1)
            if rd and rs in regs and rt in regs:
                regs[rd] = (regs[rs] + regs[rt]) & 0xFFFFFFFF
            else:
                regs.pop(rd, None)
        elif m == "c.addi4spn" and rd and len(ops) >= 3:
            rs, imm = rn(insn, 1), im(insn, 2)
            if rs in regs and imm is not None:
                regs[rd] = (regs[rs] + imm) & 0xFFFFFFFF
            else:
                regs.pop(rd, None)
        elif m in ("lw", "c.lw", "c.lwsp", "ld", "c.ld", "c.ldsp") and rd:
            regs.pop(rd, None)
        elif rd:
            regs.pop(rd, None)

    mtvec = snap.get(0x4E01C, {}).get("t0")
    gp = snap.get(0x4E02C, {}).get("gp")
    sp = snap.get(0x4E034, {}).get("sp")

    def bss(off):
        s = snap.get(off, {})
        start, end = s.get("t0"), s.get("t1")
        return {"image_offset": off, "start": start, "end": end,
                "size": (end - start) & 0xFFFFFFFF if start is not None and end is not None else None}

    def copy_at(off, label):
        s = snap.get(off, {})
        dest, src, end = s.get("t0"), s.get("t1"), s.get("t2")
        size = (end - src) & 0xFFFFFFFF if src is not None and end is not None else None
        delta = s32(size) if size is not None else None
        # The loop does lw/sw before its tail compare, so it executes at least
        # once.  None means the value is unknown, not "one iteration".
        iterations = None if delta is None else (1 if delta <= 0 else (delta + 3) // 4)
        return {"label": label, "at": off, "dest": dest, "src": src, "end": end,
                "size": size, "signed_size": delta,
                "iterations": iterations,
                "iterations_known": iterations is not None,
                "at_least_one_iteration": iterations is not None,
                "src_in_image": (src is not None and base <= src < base + len(code)),
                "executed_under_linear_startup": iterations is not None}

    return {
        "base": base,
        "gp": gp, "sp": sp, "mtvec": mtvec,
        "bss_clears": [bss(0x4E16A), bss(0x4E186), bss(0x4E1C8), bss(0x4E1E4)],
        "data_copies": [copy_at(0x4E1A6, "copy1"), copy_at(0x4E204, "copy2"),
                        copy_at(0x4E22E, "copy3"), copy_at(0x4E258, "copy4")],
    }


def summarize(t: dict, image_size: int) -> dict:
    gp, sp, mtvec = t["gp"], t["sp"], t["mtvec"]
    copies = t["data_copies"]
    bss = t["bss_clears"]
    mtvec_mode = (mtvec & 3) if mtvec is not None else None
    mtvec_base = (mtvec & ~3) if mtvec is not None else None
    mtvec_ok = (mtvec_base is not None and mtvec_mode in (0, 1)
                and RAM[0] <= mtvec_base <= RAM[1])
    # Destinations (including copy2) must fit entirely in RAM.
    dest_ok = all(
        c["dest"] is not None and c["size"] is not None
        and RAM[0] <= c["dest"] and c["dest"] + c["size"] <= RAM[1]
        for c in copies
    )
    bss_ok = all(
        b["start"] is not None and b["end"] is not None
        and RAM[0] <= b["start"] <= b["end"] <= RAM[1]
        for b in bss
    )
    # Sources must fit entirely in the image, except copy2, whose source is
    # outside the image by assumption (flash/ROM alias).
    src_ok = all(
        c["src"] is not None and c["size"] is not None
        and t["base"] <= c["src"] and c["src"] + c["size"] <= t["base"] + image_size
        for c in copies if c["label"] in ("copy1", "copy3", "copy4")
    )
    copy2 = next(c for c in copies if c["label"] == "copy2")
    copy2_external = (copy2["src"] is not None
                      and not (t["base"] <= copy2["src"] < t["base"] + image_size))
    positive = all(c["signed_size"] is not None and c["signed_size"] > 0
                   for c in copies if c["label"] in ("copy3", "copy4"))
    copy3, copy4 = copies[2], copies[3]
    chain_ok = (
        copy3["dest"] is not None and copy3["size"] is not None
        and copy4["dest"] is not None and copy4["size"] is not None
        and copy3["dest"] + copy3["size"] == copy4["dest"]
        and copy4["dest"] + copy4["size"] == bss[3]["start"]
    )
    accepted = bool(
        gp is not None and sp is not None
        and RAM[0] <= gp <= RAM[1] and RAM[0] <= sp <= RAM[1]
        and mtvec_ok and dest_ok and bss_ok and src_ok
        and copy2_external and positive and chain_ok
    )
    return {
        "base": t["base"],
        "gp": gp, "sp": sp, "mtvec": mtvec,
        "mtvec_base": mtvec_base, "mtvec_mode": mtvec_mode,
        "gp_in_ram": gp is not None and RAM[0] <= gp <= RAM[1],
        "sp_in_ram": sp is not None and RAM[0] <= sp <= RAM[1],
        "mtvec_in_ram": mtvec_ok,
        "copies_ram_ok": dest_ok, "bss_ram_ok": bss_ok,
        "sources_in_image": src_ok,
        "copy2_external": copy2_external,
        "copy3_copy4_positive": positive,
        "copy3_copy4_bss4_contiguous": chain_ok,
        "copy3_size": copies[2]["signed_size"], "copy4_size": copies[3]["signed_size"],
        "copy1_dest": copies[0]["dest"], "copy1_end": (copies[0]["dest"] + copies[0]["size"]) & 0xFFFFFFFF,
        "bss1": bss[0], "bss4": bss[3],
        "accepted": accepted,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--load-base", type=lambda x: int(x, 0), default=DEFAULT_BASE)
    ap.add_argument("--json", default=str(OUT))
    ap.add_argument("--force-check-failure", action="store_true",
                    help="deliberately fail a check and return nonzero (gate test)")
    args = ap.parse_args()
    if not CODE.is_file():
        print(f"missing {CODE}; run hi3861l_static.py first", file=sys.stderr)
        return 2
    code = CODE.read_bytes()
    chosen = trace(code, args.load_base)
    candidates = [summarize(trace(code, b), len(code)) for b in CANDIDATES]
    for c in candidates:
        c["checks"] = {k: c[k] for k in
                       ("gp_in_ram", "sp_in_ram", "mtvec_in_ram",
                        "copies_ram_ok", "bss_ram_ok", "sources_in_image",
                        "copy2_external", "copy3_copy4_positive",
                        "copy3_copy4_bss4_contiguous", "accepted")}
    result = {
        "source": str(CODE), "image_size": len(code),
        "default_base": DEFAULT_BASE,
        "coordinates": {
            "image_to_nested": "image_offset + 0x3c0",
            "image_to_body": "image_offset + 0x140",
            "image_to_runtime": "load_base + image_offset",
            "note": "decompressed image offset is not a raw-firmware file offset; the compressed payload is at file 0x6f2428 and is not linearly mappable",
        },
        "ram": {"start": RAM[0], "end": RAM[1],
                "source": "Hi3861 public memory map (RAM 0xD8000, 280K); independent of MCU image"},
        "chosen": chosen,
        "chosen_summary": summarize(chosen, len(code)),
        "candidates": candidates,
        "checks": {},
        "limitations": [
            "targeted startup trace; loads are unknown, branches not followed",
            "copy loop executes at least one lw/sw before its tail compare; iterations are inferred from the signed delta",
            "copy2 source is external to the image; only copy1/copy3/copy4 are checked against the image",
        ],
    }
    cs = result["chosen_summary"]
    copies = chosen["data_copies"]
    bss = chosen["bss_clears"]
    copy3, copy4 = copies[2], copies[3]
    chain_ok = (
        copy3["dest"] + copy3["size"] == copy4["dest"]
        and copy4["dest"] + copy4["size"] == bss[3]["start"]
    )
    nearby = [c for c in candidates if c["base"] in (0x40D3BC, 0x40D3C4, 0x40D400)]
    result["checks"] = {
        "copy3_copy4_at_least_one": all(
            c["iterations"] is not None and c["iterations"] >= 1 for c in copies
        ),
        "copy3_copy4_bss4_contiguous": chain_ok,
        "base_0x40d3c0": cs["base"] == 0x40D3C0,
        "gp_in_ram": cs["gp_in_ram"],
        "sp_in_ram": cs["sp_in_ram"],
        "mtvec_base_mode": cs["mtvec_in_ram"] and cs["mtvec_mode"] in (0, 1),
        "copy1_bss_in_ram": cs["copies_ram_ok"] and cs["bss_ram_ok"],
        "copy3_copy4_positive": cs["copy3_copy4_positive"],
        "sources_in_image": cs["sources_in_image"],
        "copy2_external_assumption": cs["copy2_external"],
        "accepted_full_conditions": cs["accepted"],
        "candidate_0x400000_rejected": next(c for c in candidates if c["base"] == 0x400000)["accepted"] is False,
        "candidate_0x410000_rejected": next(c for c in candidates if c["base"] == 0x410000)["accepted"] is False,
        "candidate_0_rejected": next(c for c in candidates if c["base"] == 0)["accepted"] is False,
        "candidate_0x40d3bc_rejected": next(c for c in nearby if c["base"] == 0x40D3BC)["accepted"] is False,
        "candidate_0x40d3c4_rejected": next(c for c in nearby if c["base"] == 0x40D3C4)["accepted"] is False,
        "candidate_0x40d400_rejected": next(c for c in nearby if c["base"] == 0x40D400)["accepted"] is False,
    }
    if args.force_check_failure:
        result["checks"]["forced_failure"] = False
    Path(args.json).write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"chosen base={chosen['base']:#x} gp={cs['gp']:#x} sp={cs['sp']:#x} mtvec={cs['mtvec']:#x}")
    for c in candidates:
        print(f"base={c['base']:#010x} gp={c['gp'] if c['gp'] is None else hex(c['gp'])} "
              f"copy3={c['copy3_size'] if c['copy3_size'] is None else hex(c['copy3_size'])} "
              f"copy4={c['copy4_size'] if c['copy4_size'] is None else hex(c['copy4_size'])} "
              f"accepted={c['accepted']}")
    print(f"checks={result['checks']}")
    print(f"json={args.json}")
    return 0 if all(result["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
