#!/usr/bin/env python3
"""Static submit/control-region and completion reconstruction.

Reviewed baseline: pending table 0xebd00 -> submit 0x490e20 writes a
descriptor copy at 0x11b5a0, total at 0x11b830 and packed count bytes at
0x40340140.  The table itself is not read by 0x490e20.  This tool follows
the two CPU consumers of 0xebd00 (completion pump 0x48d296 and serializer
callback 0x48d5b2) and the control-region writes.

No device access, no MCU execution, no runtime/RAM claim.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import hi3861l_callback_paths as paths
import hi3861l_isa as isa  # noqa: E402
import hi3861l_pending_consumer as pending  # noqa: E402
import hi3861l_send_object as send  # noqa: E402

CODE = HERE / "analysis/hi3861_code.bin"
OUT = HERE / "submit_completion_evidence.json"
ASM = HERE / "submit_completion_disassembly.asm"
CODE_SHA = send.CODE_SHA
BASE = send.BASE

CONTROL_INIT = (0x483246, 0x4832F0)
SERIALIZE = (0x48D5B2, 0x48D650)
SERIALIZE_ENTRY = (0x48D560, 0x48D5B2)
PUMP = (0x48D296, 0x48D31A)
COMPLETION = (0x48CE78, 0x48CEC4)
FREE_NODE = (0x48DCA4, 0x48DCB8)
INIT1 = (0x48DCB8, 0x48DDE2)
INIT2 = (0x48DDE2, 0x48DE64)
CONTROL = (0x490E20, 0x490EAC)

SITES = {
    "submit_copy": (0x490E48, "efa0b69d"),
    "submit_desc_addr": (0x490E42, "1f05a0b51100"),
    "submit_total_base": (0x490E54, "1f0700b81100"),
    "submit_total_store": (0x490E5A, "1cdb"),
    "submit_ptr_addr": (0x490E68, "9f073c013440"),
    "submit_ptr_store": (0x490E6E, "98c3"),
    "submit_count_base": (0x490E9A, "1f0740013440"),
    "submit_count_store": (0x490E90, "90c2"),
    "control_init_addr": (0x4832E4, "9f073c013440"),
    "control_init_value": (0x4832EA, "5547"),
    "control_init_store": (0x4832EC, "98c3"),
    "serializer_table": (0x48D5C0, "1f0400bd0e00"),
    "serializer_count": (0x48D5C8, "1c40"),
    "serializer_total": (0x48D5DE, "5840"),
    "serializer_index": (0x48D630, "93973900"),
    "serializer_entry_ptr": (0x48D636, "d847"),
    "serializer_entry_span": (0x48D63A, "9047"),
    "serializer_entry_node": (0x48D63C, "d447"),
    "serializer_call": (0x48D642, "eff0fff1"),
    "entry_count": (0x48D560 + 0x1C, "5c38"),
    "entry_index_add": (0x48D588, "93871500"),
    "entry_block_stride": (0x48D596, "2109"),
    "serializer_tail": (0x48D64C, "6fd026a1"),
    "pump_channel_null": (0x48D2FC, "99c7"),
    "pump_callback_null": (0x48D300, "89c7"),
    "completion_null": (0x48CE78, "29c5"),
    "entry_index": (0x48D582, "8c40"),
    "entry_span": (0x48D58E, "83264900"),
    "entry_header": (0x48D592, "03260900"),
    "entry_add": (0x48D598, "ef5066dc"),
    "entry_add_special": (0x48D5A8, "ef5066db"),
    "serialize_pad": (0x48D614, "ef5086d8"),
    "serialize_commit": (0x48D61C, "ef50a6d6"),
    "pump_table": (0x48D2A4, "1f0400bd0e00"),
    "pump_count": (0x48D2B8, "1c40"),
    "pump_cb": (0x48D2FE, "9c4b"),
    "pump_node": (0x48D306, "4847"),
    "pump_call": (0x48D308, "8297"),
    "pump_clear_entry": (0x48D30C, "23260900"),
    "pump_clear_total": (0x48D2BE, "23220400"),
    "pump_clear_count": (0x48D2C4, "23200400"),
    "pump_give": (0x48D2E0, "ef00305b"),
    "completion_type": (0x48CE7E, "5c29"),
    "completion_free": (0x48CE98, "ef00d060"),
    "completion_obj0": (0x48CEA0, "0849"),
    "free_list": (0x48DCAA, "1f05e0c70e00"),
    "free_append": (0x48DCB0, "eff0afe6"),
    "callback_slot0": (0x48DD70, "3ec0"),
    "callback_slot1": (0x48DD68, "3ec2"),
    "callback_slot2": (0x48DD90, "3ec4"),
    "callback_slot3": (0x48DD78, "3ec6"),
    "callback_slot4": (0x48DD80, "3ec8"),
    "callback_slot5": (0x48DD88, "3eca"),
    "callback_slot6": (0x48DD9A, "3ecc"),
    "callback_reg1": (0x48DD9C, "ef4036c4"),
    "callback_reg2": (0x48DE2C, "ef4036bb"),
    "callback_entry0": (0x48DD62, "9f0796d24800"),
    "callback_entry1": (0x48DD6A, "9f07b2d54800"),
    "callback_entry3": (0x48DD72, "9f07e0d74800"),
}


def off(addr: int) -> int:
    return addr - BASE


def image(addr: int) -> str:
    return f"0x{addr - BASE:x}" if addr >= BASE else "ROM/not-in-slice"


def insn(code: bytes, addr: int) -> dict:
    return send.get_insn(code, addr)


def verify_sites(code: bytes) -> dict:
    out = {}
    for name, (addr, want) in SITES.items():
        got = code[off(addr):off(addr) + len(bytes.fromhex(want))].hex()
        out[name] = {"runtime": f"0x{addr:08x}", "image": image(addr),
                     "expected": want, "actual": got, "ok": got == want}
    bad = {k: v for k, v in out.items() if not v["ok"]}
    if bad:
        raise ValueError(f"instruction-site mismatch: {bad}")
    return out


def fn(name: str, rng: tuple[int, int], code: bytes) -> dict:
    return send.func(name, rng, code)


def refs(code: bytes, target: int) -> dict:
    lli, raw, gp = [], [], []
    for o in range(len(code) - 5):
        w = int.from_bytes(code[o:o + 6], "little")
        if (w & 0x7F) == 0x1F and ((w >> 12) & 0xF) == 0 and ((w >> 16) & 0xFFFFFFFF) == target:
            lli.append(f"0x{BASE + o:08x}")
    for o in range(0, len(code) - 3, 2):
        if int.from_bytes(code[o:o + 4], "little") == target:
            raw.append(f"0x{BASE + o:08x}")
    delta = target - 0x11A9C0
    if -0x800 <= delta <= 0x7ff:
        for i in isa.disassemble(code, 0, len(code), BASE):
            t = i.get("text", "")
            if "gp)" in t and f"0x{delta:x}(" in t:
                gp.append(f"0x{i['addr']:08x}")
    return {"lli": lli, "raw_u32": raw, "gp_relative": gp,
            "coverage": "exact l.li, halfword-aligned raw u32 and eligible signed12 GP-relative text candidates only",
            "not_covered": ["LUI/AUIPC-derived pointers", "aliases and indirect access", "ROM/other binaries"],
            "direct_gp_eligible": -0x800<=delta<=0x7ff}


def control_region(code: bytes) -> dict:
    return {
        "0x11b5a0": {"kind": "BSS1", "refs": refs(code, 0x11B5A0),
                     "write": "0x490e42 copy destination, 0x58 bytes",
                     "read": "no additional reader established by these patterns; other addressing/indirect readers not ruled out"},
        "0x11b800": {"kind": "BSS1", "refs": refs(code, 0x11B800),
                     "write": "0x490e5a stores total at +0x30",
                     "read": "no additional reader established by these patterns; other addressing/indirect readers not ruled out"},
        "0x11b830": {"kind": "BSS1+0x30", "refs": refs(code, 0x11B830),
                     "write": "0x490e5a", "read": "no literal/eligible GP candidate established; derived/indirect readers not ruled out"},
        "0x4034013c": {"kind": "MMIO-like", "refs": refs(code, 0x4034013C),
                       "writers": ["0x4832ec: constant 0x15 in 0x483246, caller 0x487048",
                                   "0x490e6e: conditional s0+0xc"],
                       "reader": "none established by listed patterns; other local/indirect readers not ruled out"},
        "0x40340140": {"kind": "MMIO-like", "refs": refs(code, 0x40340140),
                       "writer": "0x490e90", "reader": "none established by listed patterns; other local/indirect readers not ruled out"},
        "bss1": "0x11a9c0..0x11d7b4; memmap chosen.bss_clears; no runtime observation",
    }


def callback_graph(code: bytes) -> dict:
    roles = ["serializer 0xebd00", "completion pump 0xebd00", "log/error-like",
             "serializer 0xebae4", "status/counter-like", "event/status setter",
             "channel+0x1c callback"]
    expected=[0x48D5B2,0x48D296,0x48D20C,0x48D7E0,0x48D946,0x48DB96,0x48D21E]
    tables=[]
    for which,init,registration in [(1,"0x48dcb8","0x48dd9c"),(2,"0x48dde2","0x48de2c")]:
        actual=paths.table(code,which)
        if actual["callbacks"]!=expected or actual["base_offset"]!=("0x0" if which==1 else "0x10"):
            raise ValueError("callback table instruction-derived layout mismatch")
        tables.append({
            "init":init,"table_base":"sp+"+actual["base_offset"],
            "registration":registration+" -> 0x3f29de",
            "slots":[{"offset":hex(4*i),"callback":f"0x{cb:08x}","role":roles[i]}
                     for i,cb in enumerate(actual["callbacks"])],
            "construction_trace":actual["trace"]})
    return {
        "tables":tables,
        "registration_helper":"0x3f29de outside slice; a0 table pointer established, API unknown",
        "trigger":"ROM-dependent registration candidate; invocation/event IDs/order remain unproven; no whole-program caller exclusion",
    }


def serializer_model(code: bytes) -> dict:
    entries = [{"span": 0x60, "node": "node_i"}]
    return {
        "table": "0xebd00",
        "entry_layout": {"count": "+0", "total": "+4", "span": "+8+8*i", "node": "+0xc+8*i"},
        "entry_copy": "0x48d560: node+0 -> a2, node+4 -> a3, 0x3f2b5e(dest,index,a2,a3)",
        "table_span_use": "0x48d5b2 uses table+8 for total/padding; 0x48d560 normal path re-reads node+4 as descriptor length",
        "index_unit": "increments by1 per emitted block via0x48d588/0x48d58c; current type0 has one block per node",
        "normal_two_block_requests": paths.block_requests(code,[(0x1000,0x60),(0x2000,0x40)]),
        "padding": "0x48d614 -> 0x3f2b9c for (align(total)-total)",
        "commit": "0x48d61c -> 0x3f2b86",
        "return": "0x48d620 returns descriptor index",
        "destination": "a1 from callback; unknown",
        "callers": "pointer registered in slot0; actual trigger and other callers unproven",
        "entries_example": entries,
        "0xebae4_parallel": "0x48d7e0 serializes table 0xebae4 via same 0x48d560",
    }


def completion_model(code: bytes) -> dict:
    return {
        "pump": "0x48d296 callback slot1",
        "table": "0xebd00",
        "per_entry": "if channel and callback non-null: channel+0x10(node); clear table+0xc after normal return or even when callback skipped",
        "after_loop": "clear table+4 total and table+0 count; status helpers; give 0xec7ec if pending count !=0",
        "callback": "0x48ce78: null returns; non-null type0..3 call distinct resource helpers then0x48dca4; other types append node without a resource helper",
        "type_dispatch": "null: no pool append; non-null types0..3: helper then append if helper returns; default: append only",
        "paths": {"null":paths.completion(code,False),"type0":paths.completion(code,True,0),"default7":paths.completion(code,True,7)},
        "pump_edge_cases": {"no_channel":paths.pump_slot(code,False),"no_callback":paths.pump_slot(code,True,False),"null_node":paths.pump_slot(code,True,True,False)},
        "free_list": "0xec7e0; 0x48dca4 -> 0x48d31a append",
        "trigger": "callback pointers passed to external registration-like helper; actual event invocation/timing not established",
        "reentrancy": "no explicit lock/exclusive guard observed around 0x48d296",
        "direct_edges": ["0x48d308 c.jalr channel+0x10", "0x48ce98 -> 0x48dca4", "0x48dca4 -> 0x48d31a"],
    }


def ownership_model() -> dict:
    return {
        "pending": "node in 0xeb2b0",
        "consumer": "pop removes node; table+0xc stores node pointer; no free/relink",
        "submit": "copy descriptor to 0x11b5a0; writes total/counts; ignores return",
        "serializer_callback": "reads table; passes node+0/node+4 to 0x3f2b5e; does not clear table",
        "completion_callback": "pump conditionally calls callback, then clears table entry; missing callback still clears. Resource release/helper ABI and normal return are assumptions",
        "failure": "count/copy error skips later explicit stores; consumer ignores submit result; no local relink/free; ROM post helper still called, recovery unknown",
        "race": "no exclusive guard established in reviewed local blocks; outer locking/ROM serialization not ruled out; no runtime race proven",
    }


def asm_text(fns: dict) -> str:
    lines = [
        f"# Hi3861L submit/completion; code sha256 {CODE_SHA}",
        f"# base 0x{BASE:08x}; runtime = base + image",
        "# 0x48d5b2 serializer; 0x48d296 completion pump; 0x48ce78 free chain",
        "",
    ]
    for name in ("control_init", "submit", "serializer", "serializer_entry", "pump", "completion", "free_node", "init1", "init2"):
        f = fns[name]
        lines.append(f"# {name} range {f['range'][0]}..{f['range'][1]}")
        for i in f["instructions"]:
            a = f"0x{i['addr']:08x}" if isinstance(i["addr"], int) else str(i["addr"])
            t = i.get("branch_target")
            lines.append(f"{a}  {i['bytes']:12s}  {i['text']}" + (f"  ; -> {t}" if t else ""))
        lines.append("")
    return "\n".join(lines)


def analyze(code: bytes) -> dict:
    sites = verify_sites(code)
    fns = {
        "control_init": fn("control_init", CONTROL_INIT, code),
        "submit": fn("submit", CONTROL, code),
        "serializer": fn("serializer", SERIALIZE, code),
        "serializer_entry": fn("serializer_entry", SERIALIZE_ENTRY, code),
        "pump": fn("pump", PUMP, code),
        "completion": fn("completion", COMPLETION, code),
        "free_node": fn("free_node", FREE_NODE, code),
        "init1": fn("init1", INIT1, code),
        "init2": fn("init2", INIT2, code),
    }
    unknown = {k: v["unknown"] for k, v in fns.items() if v["unknown"]}
    ctrl = control_region(code)
    cb = callback_graph(code)
    checks = {
        "code_sha256": hashlib.sha256(code).hexdigest() == CODE_SHA,
        "sites_exact": all(v["ok"] for v in sites.values()),
        "no_unknown_in_analyzed_functions": not unknown,
        "control_11b5a0_only_submit": ctrl["0x11b5a0"]["refs"]["lli"] == ["0x00490e42"],
        "control_11b800_only_submit": ctrl["0x11b800"]["refs"]["lli"] == ["0x00490e54"],
        "control_4034013c_two_writers": ctrl["0x4034013c"]["refs"]["lli"] == ["0x004832e4", "0x00490e68"],
        "control_40340140_only_submit": ctrl["0x40340140"]["refs"]["lli"] == ["0x00490e9a"],
        "serializer_reads_table": insn(code, 0x48D5C0)["text"] == "l.li s0, 0x000ebd00",
        "serializer_entry_node4": insn(code, 0x48D58E)["text"] == "lw a3, 4(s2)",
        "serializer_entry_node0": insn(code, 0x48D592)["text"] == "lw a2, 0(s2)",
        "serializer_index_unit": isa._branch_target(insn(code, 0x48D598)) == 0x3F2B5E,
        "serializer_pad_target": isa._branch_target(insn(code, 0x48D614)) == 0x3F2B9C,
        "serializer_commit_target": isa._branch_target(insn(code, 0x48D61C)) == 0x3F2B86,
        "serializer_ret_index": insn(code, 0x48D620)["text"] == "c.lwsp a0, 8(sp)",
        "pump_callback_plus10": insn(code, 0x48D2FE)["text"] == "c.lw a5, 0x10(a5)",
        "pump_channel_cb_48ce78": int.from_bytes(code[0x4A166C - BASE:0x4A1670 - BASE], "little") == 0x48CE78,
        "pump_clears_entry": insn(code, 0x48D30C)["text"] == "sw zero, 0xc(s2)",
        "pump_clears_count": insn(code, 0x48D2C4)["text"] == "sw zero, 0(s0)",
        "completion_type": insn(code, 0x48CE7E)["text"] == "c.lbu a5, 20(a0)",
        "completion_free_target": isa._branch_target(insn(code, 0x48CE98)) == 0x48DCA4,
        "free_node_list": insn(code, 0x48DCAA)["text"] == "l.li a0, 0x000ec7e0",
        "free_append_target": isa._branch_target(insn(code, 0x48DCB0)) == 0x48D31A,
        "callback_slots_same": [x["callback"] for x in cb["tables"][0]["slots"]] ==
                              [x["callback"] for x in cb["tables"][1]["slots"]],
        "callback_reg_target": isa._branch_target(insn(code, 0x48DD9C)) == 0x3F29DE,
        "callback_reg2_target": isa._branch_target(insn(code, 0x48DE2C)) == 0x3F29DE,
        "control_init_15": insn(code, 0x4832EA)["text"] == "c.li a4, 0x15",
        "control_copy_len": insn(code, 0x490E3A)["text"] == "addi a3, zero, 0x58",
    }
    return {
        "schema": "okam.hi3861l.submit_completion_evidence.v3",
        "inputs": {"code": {"path": str(CODE), "sha256": hashlib.sha256(code).hexdigest(),
                            "size": len(code)}},
        "coordinates": {"base": f"0x{BASE:08x}", "runtime": "0x40d3c0 + image"},
        "functions": fns,
        "sites": sites,
        "control_region": ctrl,
        "callback_graph": cb,
        "serializer": serializer_model(code),
        "completion": completion_model(code),
        "ownership": ownership_model(),
        "graph": {
            "nodes": ["pending", "consumer", "table", "submit", "control",
                      "serializer", "ROM_add", "pump", "completion", "pool",
                      "registration", "hardware_unknown"],
            "edges": [
                {"from":"pending","to":"consumer","kind":"direct pop","evidence":"0x48dae8 ->0x48d394"},
                {"from":"consumer","to":"table","kind":"direct stores","evidence":"0x48dafe/0x48db02"},
                {"from":"consumer","to":"submit","kind":"direct call with descriptor, not table","evidence":"0x48db3c ->0x490e20"},
                {"from":"table","to":"serializer","kind":"data read; invocation unknown","evidence":"0x48d5c0"},
                {"from":"serializer","to":"ROM_add","kind":"direct call, external ABI unknown","evidence":"0x48d598 ->0x3f2b5e"},
                {"from":"table","to":"pump","kind":"data read; invocation unknown","evidence":"0x48d2a4"},
                {"from":"pump","to":"completion","kind":"conditional indirect callback with known initial table","evidence":"0x48d2fc/0x48d300/0x48d308"},
                {"from":"completion","to":"pool","kind":"non-null and normal-return path","evidence":"0x48ce98 ->0x48dca4 ->0x48d31a"},
                {"from":"submit","to":"control","kind":"copy request plus conditional stores on success","evidence":"0x490e48/0x490e5a/0x490e90"},
                {"from":"registration","to":"serializer","kind":"registered pointer only, invocation unknown","evidence":"two instruction-derived tables ->0x3f29de"},
                {"from":"registration","to":"pump","kind":"registered pointer only, invocation unknown","evidence":"two instruction-derived tables ->0x3f29de"},
                {"from":"control","to":"hardware_unknown","kind":"hypothesis only","evidence":"hardware use unproven"},
            ],
            "negative_observations":["reviewed submit takes descriptor rather than table pointer; not an executable table->submit edge"],
        },
        "checks": checks,
        "coverage": {
            "submit": "0x490e20..0x490eac",
            "serializer": "0x48d5b2..0x48d650",
            "completion_pump": "0x48d296..0x48d31a",
            "completion_callback": "0x48ce78..0x48cec4",
            "callback_registration": "0x48dd62/0x48ddf4 -> 0x3f29de",
            "last_cpu_station": "0x490e20 conditional stores; callback bodies locally decoded, actual event invocation not established",
        },
        "limitations": [
            "No runtime/RAM/wire capture.",
            "0x3f29de, 0x3f2b5e, 0x3f2b86, 0x3f2b9c, 0x3f3032 and 0x3f2af0 are ROM; ABI/implementation unknown.",
            "Reader inventory is pattern-limited; LUI/AUIPC/alias/indirect/ROM readers not excluded. Hardware consumption is unproven.",
            "0x4034013c has a constant 0x15 writer and a conditional pointer writer; register role unproven.",
            "Pointers passed to0x3f29de; its registration/trigger semantics and actual callback invocation remain assumptions.",
            "No exclusive ownership/reentrancy guard observed; timing and double-callback safety unproven.",
        ],
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--code", default=str(CODE))
    ap.add_argument("--json", default=str(OUT))
    ap.add_argument("--asm", default=str(ASM))
    ap.add_argument("--force-check-failure", action="store_true")
    args = ap.parse_args(argv)
    code = Path(args.code).read_bytes()
    ev = analyze(code)
    if args.force_check_failure:
        ev["checks"]["forced_failure"] = False
    Path(args.json).write_text(json.dumps(ev, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    Path(args.asm).write_text(asm_text(ev["functions"]), encoding="utf-8")
    print(f"code sha256: {ev['inputs']['code']['sha256']}")
    print(f"blocks: serializer={len(ev['functions']['serializer']['blocks'])} pump={len(ev['functions']['pump']['blocks'])} completion={len(ev['functions']['completion']['blocks'])}")
    print(f"checks: {json.dumps(ev['checks'], sort_keys=True)}")
    print(f"json: {args.json}")
    print(f"asm: {args.asm}")
    return 0 if all(ev["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
