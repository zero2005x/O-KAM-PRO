#!/usr/bin/env python3
"""Static reconstruction of the Hi3861L send object and TX queue.

Scope: one local code slice, read-only.  The analysis stops at the point where
the 4-byte local header has been written and the node has been appended to the
pending list / signalled.  It does not claim an on-wire frame.

Key functions:
  0x48d09e  send entry (buffer, len)
  0x46295e  allocation wrapper (len + alignment/headroom)
  0x4836a4  +0x40 headroom wrapper
  0x4836c6  reserve/write-pointer setup
  0x48cf8e  node constructor (pulls a free node from 0xec7e0)
  0x48d436  4-byte local header builder
  0x48d31a  pending-list append
  0x48dc24  queue/callback selector
  0x48e092  semaphore give

No device access, no execution, no RAM dump.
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
import hi3861l_send_arithmetic as arithmetic
import hi3861l_memmap as mm  # noqa: E402

CODE = HERE / "analysis/hi3861_code.bin"
OUT = HERE / "send_object_evidence.json"
HELPERS = HERE / "helper_evidence.json"
ASM = HERE / "send_object_disassembly.asm"
CODE_SHA = "e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7"
BASE = 0x40D3C0

SEND = (0x48D09E, 0x48D15C)
ALLOC_WRAP = (0x46295E, 0x4629A4)
CORE_ALLOC = (0x483606, 0x483698)
HEADROOM_WRAP = (0x4836A4, 0x4836C6)
SETUP = (0x4836C6, 0x4836F0)
NODE = (0x48CF8E, 0x48CFFA)
HEADER = (0x48D436, 0x48D4C8)
LIST_APPEND = (0x48D31A, 0x48D34C)
QUEUE = (0x48DC24, 0x48DC92)
POOL_POP = (0x48DC92, 0x48DCA4)
SEM_GIVE = (0x48E092, 0x48E0A8)
PUMP = (0x48D296, 0x48D31A)

REASON_GET = (0x421836, 0x421840)
REASON_SET = (0x421840, 0x42184A)
RESET_FLAG = (0x422432, 0x422496)
POST_ADJUST = (0x424AE4, 0x424B3C)

HEADROOM_GET = (0x48D408, 0x48D412)
HEADROOM_SET = (0x48D3FE, 0x48D408)

# Exact sites used as mutation-sensitive anchors.
SITES = {
    "alloc_headroom_add_54": (0x4836B4, "93870704"),
    "alloc_headroom_add_18": (0x4836BC, "93870704"),
    "alloc_store_50": (0x483688, "23282405"),
    "alloc_store_54": (0x48368C, "232a2405"),
    "alloc_store_18": (0x483690, "232c0400"),
    "alloc_store_1c": (0x483694, "44cc"),
    "setup_field_c": (0x4836DA, "4cc5"),
    "setup_field_18": (0x4836D8, "1ccd"),
    "send_copy_dest_load": (0x48D0F4, "6848"),
    "send_copy_call": (0x48D0FC, "efe066f2"),
    "send_get_headroom": (0x48D10A, "fd2c"),
    "send_ptr_load": (0x48D10C, "7c48"),
    "send_ptr_sub": (0x48D110, "898f"),
    "send_length_add": (0x48D12C, "3a95"),
    "send_ptr_store": (0x48D12A, "7cc8"),
    "send_field_c_store": (0x48D12E, "48c4"),
    "send_node_type0": (0x48D140, "eff0ffe4"),
    "send_queue_call": (0x48D14E, "ef00702d"),
    "node_data_ptr": (0x48CFD0, "fc48"),
    "node_data_len": (0x48CFD4, "dc44"),
    "node_round_mask": (0x48CFDC, "819b"),
    "node_flag_branch": (0x48CFD6, "63940900"),
    "header_preserve_b1": (0x48D4C0, "819b"),
    "header_offset_sub": (0x48D4A0, "1d8d"),
    "header_offset_sub4": (0x48D4A2, "7115"),
    "node_round_len": (0x48CFDA, "fd07"),
    "node_store_ptr": (0x48CFD2, "1cc0"),
    "node_store_len": (0x48CFDE, "5cc0"),
    "queue_status_branch": (0x48DC48, "6317f700"),
    "queue_flag_branch": (0x48DC54, "8de3"),
    "queue_header_call": (0x48DC78, "eff0effb"),
    "queue_list_call": (0x48DC84, "eff06fe9"),
    "queue_sem_call": (0x48DC88, "2921"),
    "header_store_b0": (0x48D472, "1ca0"),
    "header_store_b1": (0x48D4C4, "08b0"),
    "header_store_b2": (0x48D496, "3ca0"),
    "header_store_b3": (0x48D488, "2cb0"),
    "channel_register_arg": (0x48D1A6, "9f05bc0b0e00"),
    "channel_register_store": (0x48DCCC, "0cc0"),
    "headroom_setter_arg": (0x48DBDE, "13054002"),
    "headroom_setter_call": (0x48DBE2, "eff0df81"),
    "reset_status_load": (0x42243C, "8423"),
    "reset_status_cmp": (0x422440, "6399f404"),
    "reset_flag_load": (0x42244A, "dc43"),
    "reset_flag_store": (0x422452, "1cc1"),
    "reason_adjust_lower_bound": (0x41BCB8, "930744ff"),
    "reason_adjust_width": (0x41BCBC, "1949"),
    "reason_adjust_branch": (0x41BCBE, "6367f900"),
    "reason_getter_load": (0x42183C, "8843"),
}


def off(addr: int) -> int:
    return addr - BASE


def func(name: str, rng: tuple[int, int], code: bytes) -> dict:
    """Reachable CFG within one function range."""
    start, end = rng
    ctx = isa.DecodeContext.create(code, BASE)
    seen: dict[int, dict] = {}
    work = [start]
    while work:
        a = work.pop()
        if a in seen or not (start <= a < end):
            continue
        ins = isa.decode_one(ctx, off(a))
        if a + ins["length"] > end:
            break
        seen[a] = ins
        m = ins.get("mnemonic", "")
        nxt = a + ins["length"]
        t = isa._branch_target(ins)
        if m in ("ret", "c.jr"):
            continue
        if m in ("j", "c.j", "tail"):
            if t is not None and start <= t < end:
                work.append(t)
            continue
        if m in ("c.jalr", "jalr"):
            if nxt < end:
                work.append(nxt)
            continue
        if m in ("jal", "c.jal"):
            # A direct call has a target outside this function and a
            # fallthrough inside it.  Do not inline the callee.
            if nxt < end:
                work.append(nxt)
            continue
        if t is not None and start <= t < end:
            work.append(t)
        if nxt < end:
            work.append(nxt)

    insns = [seen[a] for a in sorted(seen)]
    # Leaders: entry, branch targets, fallthrough after control transfers.
    leaders = {start}
    for ins in insns:
        m = ins.get("mnemonic", "")
        nxt = ins["addr"] + ins["length"]
        t = isa._branch_target(ins)
        if m in ("ret", "c.jr"):
            continue
        if m in ("j", "c.j", "tail"):
            if t is not None and start <= t < end:
                leaders.add(t)
            continue
        if m in ("c.jalr", "jalr"):
            if nxt < end:
                leaders.add(nxt)
            continue
        if m in ("jal", "c.jal"):
            if nxt < end:
                leaders.add(nxt)
            if t is not None and start <= t < end:
                leaders.add(t)
            continue
        if t is not None or m.startswith("b") or m in ("c.beqz", "c.bnez"):
            if t is not None and start <= t < end:
                leaders.add(t)
            if nxt < end:
                leaders.add(nxt)
    leaders = sorted(a for a in leaders if start <= a < end)
    by_addr = {x["addr"]: x for x in insns}
    blocks = []
    for i, leader in enumerate(leaders):
        limit = leaders[i + 1] if i + 1 < len(leaders) else end
        body = [x for x in insns if leader <= x["addr"] < limit]
        if not body:
            continue
        term = body[-1]
        m = term.get("mnemonic", "")
        succ = []
        t = isa._branch_target(term)
        if m in ("j", "c.j", "tail"):
            if t is not None:
                succ.append(t)
        elif m in ("ret", "c.jr"):
            pass
        elif m in ("c.jalr", "jalr"):
            nxt = term["addr"] + term["length"]
            if nxt < end:
                succ.append(nxt)
            succ.append("indirect")
        elif m in ("jal", "c.jal"):
            nxt = term["addr"] + term["length"]
            if nxt < end:
                succ.append(nxt)
        else:
            if t is not None:
                succ.append(t)
            nxt = term["addr"] + term["length"]
            if nxt < end:
                succ.append(nxt)
        blocks.append({
            "start": f"0x{leader:08x}",
            "end": f"0x{limit:08x}",
            "instructions": [
                {"addr": f"0x{x['addr']:08x}", "bytes": x["bytes"],
                 "text": x["text"], "unknown": x["unknown"]}
                for x in body
            ],
            "bytes_hex": "".join(x["bytes"] for x in body),
            "terminator": term["text"],
            "terminator_bytes": term["bytes"],
            "branch_condition": (
                term["text"] if (m.startswith("b") or m in
                                 ("c.beqz", "c.bnez", "c.j", "c.jal", "j", "jal",
                                  "jalr", "c.jr", "c.jalr", "ret"))
                else None
            ),
            "successors": [f"0x{x:08x}" if isinstance(x, int) else x for x in succ],
            "unknown_count": sum(1 for x in body if x["unknown"]),
        })
    return {
        "range": [f"0x{start:08x}", f"0x{end:08x}"],
        "instructions": [
            {**isa.public_insn(x),
             "branch_target": (f"0x{isa._branch_target(x):08x}" if isa._branch_target(x) is not None else None)}
            for x in insns
        ],
        "blocks": blocks,
        "unknown": [{"addr": f"0x{x['addr']:08x}", "bytes": x["bytes"]}
                    for x in insns if x["unknown"]],
    }


def get_insn(code: bytes, addr: int) -> dict:
    ctx = isa.DecodeContext.create(code, BASE)
    return isa.decode_one(ctx, off(addr))


def verify_sites(code: bytes) -> dict:
    out = {}
    for name, (addr, want) in SITES.items():
        got = code[off(addr):off(addr) + len(bytes.fromhex(want))].hex()
        out[name] = {"addr": f"0x{addr:08x}", "expected": want, "actual": got,
                     "ok": got == want}
    bad = {k: v for k, v in out.items() if not v["ok"]}
    if bad:
        raise ValueError(f"instruction-site mismatch: {bad}")
    return out


def field_table(code: bytes) -> list[dict]:
    def ev(addr, effect, confidence="L2"):
        ins = get_insn(code, addr)
        return {"addr": f"0x{addr:08x}", "image": f"0x{off(addr):x}",
                "bytes": ins["bytes"], "text": ins["text"],
                "effect": effect, "confidence": confidence}
    return [
        {"offset": "0x0c", "width": 4, "name": "padded_span_length",
         "confidence": "partial",
         "evidence": [
             ev(0x4836DA, "obj[0x0c] = old + len in setup"),
             ev(0x48D12E, "obj[0x0c] = G + old_obj[0x0c]; a0 still holds G"),
             ev(0x48CFD4, "node[0x04] = obj[0x0c]"),
         ],
         "note": "On this send path old=application len, then +G. Numeric span length is proven; downstream interpretation still requires the consumer."},
        {"offset": "0x18", "width": 4, "name": "write_offset", "confidence": "L2",
         "evidence": [
             ev(0x483690, "allocator initializes obj[0x18]=0"),
             ev(0x4836BC, "headroom wrapper adds 0x40"),
             ev(0x4836D8, "setup adds len"),
         ]},
        {"offset": "0x1c", "width": 4, "name": "capacity", "confidence": "L2",
         "evidence": [
             ev(0x483694, "allocator stores buffer size"),
             ev(0x4836DC, "setup compares capacity with new offset"),
         ]},
        {"offset": "0x50", "width": 4, "name": "base_pointer", "confidence": "L2",
         "evidence": [ev(0x483688, "allocator stores allocated buffer pointer")]},
        {"offset": "0x54", "width": 4, "name": "current_pointer", "confidence": "L2",
         "evidence": [
             ev(0x48368C, "allocator stores buffer pointer"),
             ev(0x4836B4, "headroom wrapper adds 0x40"),
             ev(0x48D0F4, "copy destination load"),
             ev(0x48D12A, "pointer is replaced by pointer - headroom_byte"),
         ],
         "note": "Mutable role: payload pointer at the copy; header/base pointer after 0x48d12a. Do not treat 0x54 as an inline offset."},
        {"offset": "0x58", "width": 4, "name": "total_size_candidate", "confidence": "unknown",
         "evidence": [ev(0x483682, "allocator stores s1+0x80")],
         "note": "Numeric capacity+0x80 (object size), not buffer-pointer+0x80. Downstream use not established."},
        {"offset": "0x60", "width": 4, "name": "state_flag", "confidence": "unknown",
         "evidence": [ev(0x483686, "allocator stores 1")]},
        {"offset": "0x64", "width": 4, "name": "owner_or_context", "confidence": "unknown",
         "evidence": [ev(0x46297E, "allocation wrapper clears it")]},
    ]


def node_table(code: bytes) -> list[dict]:
    def ev(addr, effect):
        ins = get_insn(code, addr)
        return {"addr": f"0x{addr:08x}", "bytes": ins["bytes"], "text": ins["text"],
                "effect": effect}
    return [
        {"offset": "0x00", "name": "data_or_header_ptr", "evidence": [ev(0x48CFD0, "node[0]=obj[0x54]"), ev(0x48CFD2, "store")]},
        {"offset": "0x04", "name": "padded_span_length", "evidence": [ev(0x48CFD4, "node[4]=obj[0x0c]"), ev(0x48CFDE, "store/rounding")],
         "note": "For type0/flag0 in this send path node[4]=align_up(L+G,32). It is a numeric padded span, not a payload-end pointer; consumer meaning remains open."},
        {"offset": "0x10", "name": "object_ptr", "evidence": [ev(0x48CFBA, "node[0x10]=obj")]},
        {"offset": "0x14", "name": "type_byte", "evidence": [ev(0x48CFBC, "node[0x14]=type; type 0 for send")]},
        {"offset": "0x18", "name": "completion_callback", "evidence": [ev(0x48CFB4, "node[0x18]=0x48ce78")]},
        {"offset": "0x1c", "name": "list_next", "evidence": [ev(0x48D32E, "node[0x1c]=list head"), ev(0x48D338, "link")]},
        {"offset": "0x20", "name": "list_prev", "evidence": [ev(0x48D334, "node[0x20]=old tail/sentinel predecessor")]},
    ]


def header_formula(length, seq=0, g=0x40, opt0=1, opt4=0, opt8=0,
                   previous=(0, 0, 0, 0)):
    offset = (g - opt8 - 4) & 0xFF
    return [
        ((opt0 & 7) << 4) | (opt4 & 15) | ((offset & 1) << 7),
        (previous[1] & 0xE0) | ((offset >> 1) & 31),
        ((length & 15) << 4) | (seq & 15),
        (length >> 4) & 255,
    ]


def header_model(code=None) -> dict:
    code = CODE.read_bytes() if code is None else code
    def pack(length, g=0x40):
        return arithmetic.header(code, length, g=g)["bytes"]
    vectors = [
        dict(length=4), dict(length=2), dict(length=4,g=0x24),
        dict(length=0x5dc,g=0x24,seq=255,opt0=5,opt4=9,opt8=2,previous=(255,0xe0,255,255)),
        dict(length=4,g=0x80),  # offset truncates to six encoded bits
    ]
    for values in vectors:
        if arithmetic.header(code, **values)["bytes"] != header_formula(**values):
            raise ValueError("header instruction arithmetic differs from formula")
    return {
        "description": "Local pending-queue header stores; not a runtime/wire capture.",
        "fields": [
            {"byte":0,"bits":"0-3","meaning":"options[4] low nibble"},
            {"byte":0,"bits":"4-6","meaning":"options[0] low 3 bits"},
            {"byte":0,"bits":"7","meaning":"offset bit0"},
            {"byte":1,"bits":"0-4","meaning":"offset bits1..5"},
            {"byte":1,"bits":"5-7","meaning":"preserved old header byte1 bits5..7"},
            {"byte":2,"bits":"0-3","meaning":"sequence low nibble"},
            {"byte":2,"bits":"4-7","meaning":"length low nibble"},
            {"byte":3,"bits":"0-7","meaning":"length bits4..11"},
        ],
        "offset_formula": "raw=(G_header-opt8-4)&0xff; encoded=raw&0x3f; byte1=(old_byte1&0xe0)|((raw>>1)&0x1f)",
        "headroom_getter": "0x48d408 loads byte at 0xe0be0; initial copy4 value0x40, runtime mutable",
        "headroom_setter": "0x48d3fe writes a0; observed direct caller passes0x24; no whole-program uniqueness claim",
        "assumptions": [
            "G_pointer at 0x48d10a equals G_header at 0x48d498 for payload-address examples",
            "zeroed header storage and seq=0 for illustrated hex bytes; zeroing uses inferred ROM memset ABI",
            "For H+4+encoded_offset+opt8=P, raw offset must fit six bits without truncation",
        ],
        "examples": {
            "version_len4_seq0": {"offset_byte_value":0x3c,"header_hex":bytes(pack(4)).hex(),
                "header_bytes":pack(4),"payload_start":"node[0] + 4 + 0x3c = node[0] + 0x40"},
            "wakeup_len2_seq0": {"offset_byte_value":0x3c,"header_hex":bytes(pack(2)).hex(),
                "header_bytes":pack(2),"payload_start":"node[0] + 4 + 0x3c = node[0] + 0x40"},
            "formula_G24_len4_seq0": {"offset_byte_value":0x20,"header_hex":bytes(pack(4,0x24)).hex(),
                "header_bytes":pack(4,0x24),"payload_start":"node[0] + 4 + 0x20 = node[0] + 0x24",
                "note":"formula-only; stable G/zeroed storage assumptions, not runtime evidence"},
        },
        "arithmetic_vectors_checked": len(vectors),
    }


def symbolic_model(code=None) -> dict:
    code = CODE.read_bytes() if code is None else code
    examples = {}
    for label, b, length, g in [("L4_B1000_G40",0x1000,4,0x40),
                                ("L2_B1000_G40",0x1000,2,0x40),
                                ("L4_B1000_G24",0x1000,4,0x24)]:
        result = arithmetic.adjustment(code,b+0x40,length,g)
        if result["object_0c"] != length+g or result["node4"] != (length+g+31)&~31:
            raise ValueError("send arithmetic disagrees with G+L/round32")
        examples[label] = {
            "capacity_bytes":hex(length+0x5f),"cursor":hex(b+0x40),
            "node0":hex(result["header_pointer"]),"field_c":hex(result["object_0c"]),
            "node4":hex(result["node4"]),"payload_start":hex(b+0x40),
            "header_hex":bytes(arithmetic.header(code,length,g=g)["bytes"]).hex(),
            "register_trace": result["trace"],
        }
    return {
        "assumptions": [
            "Successful allocation and inferred memset/copy/save-restore helper ABIs",
            "Aligned B for numeric examples; general P=align_up(B+0x40,32)",
            "G_pointer is the getter value at0x48d10a; G_header is a second read at0x48d498",
            "Hex header examples require stable G, zeroed storage, seq0/options[1,0,0]",
            "L in1..0x5dc; constructor type0/flag0 on this send path",
        ],
        "capacity":"L + 0x5f bytes",
        "cursor_before_copy":"B + 0x40",
        "general_cursor":"P=align_up(B+0x40,32)",
        "offset_before_copy":"P-B",
        "setup_return":"P",
        "copy_destination":"B + 0x40",
        "copy_length":"L",
        "ptr_after_subtract":"P-G_pointer",
        "field_c_after":"L + G_pointer",
        "node0":"P-G_pointer",
        "node4":"align_up(L+G_pointer,32) for flag0; L+G_pointer otherwise",
        "header_offset":"encoded_offset=((G_header-opt8-4)&0xff)&0x3f",
        "payload_start_from_header":"H+G_pointer; equals H+4+encoded_offset+opt8 only under stable G and six-bit fit",
        "payload_start_with_G40":"B + 0x40",
        "node4_note":"Numeric padded span length; independent of B. No pointer+len arithmetic at0x48d12c. Consumer meaning still open.",
        "numeric_examples":examples,
    }


def queue_model(code: bytes) -> dict:
    return {
        "entry": "0x48dc24",
        "arguments": {"a0": "node", "a1": "len (application length, 16-bit at 0x48d146..0x48d14c)", "a2": "options pointer (sp in 0x48d09e)"},
        "status_call": "0x48dc3c -> 0x3f2fce; result inspected at sp+0x18",
        "branch": {
            "status_eq_5": "0x48dc48 bne a4,a5,0xe -> status != 5 takes 0x48dc56",
            "flag": "*(u8*)0xebcfc; bnez at 0x48dc54 -> 0x48dc76",
            "queue_condition": "status == 5 AND *(u8*)0xebcfc != 0",
            "direct_callback_path": "0x48dc56: load *(u32*)0xeb250; if non-null, load +0x10 and call with a0=node",
            "direct_path_effect": "table+0x10 = 0x48ce78; for type 0 it loads node+0x10 (object) and calls 0x48ce52, a completion/free-like path; no on-wire send is proven here",
            "queue_path": "0x48dc76: header builder, list append, semaphore give",
        },
        "queue_path": [
            {"addr": "0x48dc78", "call": "0x48d436", "effect": "write 4-byte header at node[0]"},
            {"addr": "0x48dc84", "call": "0x48d31a", "effect": "append node to list head 0xeb2b0"},
            {"addr": "0x48dc88", "call": "0x48e092", "effect": "give semaphore at 0xec7ec"},
        ],
        "node_pool": {
            "get": "0x48cf98 -> 0x48dc92 -> 0x48d394; head 0xec7e0",
            "zero": "0x48cfa0 memset(node,0,0x24)",
            "node_size": "0x24",
            "note": "free-list pop, not a general heap allocation",
        },
        "completion": {
            "callback": "0x48ce78",
            "type0": "0x48cea8 loads node+0x10 and calls 0x48ce52",
            "note": "completion/free-like; not proven to transmit",
        },
        "list_append": {
            "function": "0x48d31a", "head": "0xeb2b0",
            "node_links": ["+0x1c", "+0x20"], "count": "head+8",
            "evidence": "0x48d32e..0x48d340",
        },
        "semaphore": {"function": "0x48e092", "object": "0xec7ec", "op": "give/up-like under helper ABI assumption; observed args are *(0xec7ec),1", "confidence":"L2 call/arguments; helper identity inferred"},
        "channel_table": {
            "global": "0xeb250",
            "writer": "0x48dccc c.sw a1,0(s0); caller 0x48d1ac passes a1=0xe0bbc",
            "table_addr": "0xe0bbc",
            "words": ["0x48cf82", "0x48cf6a", "0x48cf52", "0x48cffa",
                      "0x48ce78", "0x48ced0", "0x48cec4", "0x00000000"],
            "direct_callback": "table+0x10 = 0x48ce78; type0 in 0x48ce78 reads node+0x10 and calls 0x48ce52 (completion/free-like)",
            "provenance": "copy4 initialized data at image 0x9429c; registration call at 0x48d1ac",
        },
        "excluded_paths": [
            {"function": "0x48d296", "observation": "pump over table 0xebd00 calling channel 0xeb250 +0x10", "reason": "no proven link to 0xeb2b0 pending list"},
            {"function": "0x48dc92/0x48d394", "observation": "pop from 0xec7e0 free list used by node constructor", "reason": "not the 0xeb2b0 pending list"},
        ],
        "stop": "No consumer call that combines the 4-byte header and the payload into an on-wire frame was proven in this slice.",
    }


def sparse_memory(code: bytes) -> list[dict]:
    t = mm.trace(code, BASE)
    bss = t["bss_clears"]
    def loc(addr, name, kind, note, initial="unknown"):
        return {"addr": f"0x{addr:08x}", "name": name, "kind": kind,
                "initial": initial, "note": note}
    return [
        loc(0xE0BE0, "send_headroom_byte", "copy4", "byte at image 0x942c0 is 0x40; getter 0x48d408/setter 0x48d3fe", "0x40"),
        loc(0xEB2B0, "pending_list_head", "bss", "list head for 0x48d31a; links/count at +0/+4/+8", "zero"),
        loc(0xEB250, "channel_object_ptr", "bss", "indirect +0x10/+0x1c callbacks", "zero"),
        loc(0xEBCFC, "queue_gate_flag", "bss", "tested at 0x48dc54", "zero"),
        loc(0xEBCFD, "header_sequence", "bss", "incremented by 0x48d436", "zero"),
        loc(0xEC7EC, "tx_semaphore", "bss", "given by 0x48e092", "zero"),
        loc(0xE1C14, "wakeup_reason_global", "bss", "getter 0x421836; setter 0x421840", "zero"),
        loc(0xE1C18, "reset_status_byte", "bss", "checked by 0x422432", "zero"),
        loc(0xE1C7C, "reset_info_struct", "bss", "+0x4 is read at 0x42244a as reset flag", "zero"),
        loc(0xE30B0, "wakeup_post_adjust_mode", "bss", "read by 0x424ae4", "zero"),
        {"bss_ranges": bss},
    ]


def helpers(code: bytes) -> dict:
    return {
        "reason_getter": {
            "range": ["0x421836", "0x421840"],
            "cfg": func("reason_getter", REASON_GET, code),
            "semantics": "return *(u32*)0xe1c14",
        },
        "reason_setter": {
            "range": ["0x421840", "0x42184a"],
            "cfg": func("reason_setter", REASON_SET, code),
            "semantics": "*(u32*)0xe1c14 = a0",
        },
        "reset_flag_helper": {
            "range": ["0x422432", "0x422496"],
            "cfg": func("reset_flag_helper", RESET_FLAG, code),
            "semantics": "status = *(u8*)0xe1c18; if status != 1 return 0; else *out = *(u32*)0xe1c80; return 1",
        },
        "headroom_getter": {
            "range": ["0x48d408", "0x48d412"],
            "cfg": func("headroom_getter", HEADROOM_GET, code),
            "semantics": "return *(u8*)0xe0be0; static image byte 0x40",
        },
        "headroom_setter": {
            "range": ["0x48d3fe", "0x48d408"],
            "cfg": func("headroom_setter", HEADROOM_SET, code),
            "semantics": "*(u8*)0xe0be0 = a0; observed caller 0x48dbe2 passes 0x24",
        },
        "post_adjust": {
            "range": ["0x424ae4", "0x424b3c"],
            "cfg": func("post_adjust", POST_ADJUST, code),
            "semantics": "mode = *(u32*)0xe30b0; if mode != 3 return *(u32*)0xe30ac; if mode==3 call 0x4710c6 with stack options; return 2/3. Wakeup calls this helper only for unsigned(reason-12)<=6, i.e. reason12..18; in that branch it subtracts10 unless result==6.",
        },
    }


def asm_text(functions: dict) -> str:
    lines = [
        f"# Hi3861L send object / queue; code sha256 {CODE_SHA}",
        f"# load base 0x{BASE:08x}; image->runtime add 0x{BASE:x}",
        "# 0x48d09e: send object allocation -> copy -> header -> queue",
        "",
    ]
    for name in ("send", "alloc", "core_alloc", "headroom", "setup", "node", "header", "queue", "list", "sem"):
        f = functions[name]
        lines.append(f"# {name} range {f['range'][0]}..{f['range'][1]}")
        for ins in f["instructions"]:
            a = ins["addr"]
            a = f"0x{a:08x}" if isinstance(a, int) else str(a)
            t = ins.get("branch_target")
            suffix = f"  ; -> {t}" if t else ""
            lines.append(f'{a}  {ins["bytes"]:12s}  {ins["text"]}{suffix}')
        lines.append("")
    return "\n".join(lines)


def analyze(code: bytes) -> dict:
    sites = verify_sites(code)
    fns = {
        "send": func("send", SEND, code),
        "alloc": func("alloc", ALLOC_WRAP, code),
        "core_alloc": func("core_alloc", CORE_ALLOC, code),
        "headroom": func("headroom", HEADROOM_WRAP, code),
        "setup": func("setup", SETUP, code),
        "node": func("node", NODE, code),
        "header": func("header", HEADER, code),
        "queue": func("queue", QUEUE, code),
        "list": func("list", LIST_APPEND, code),
        "sem": func("sem", SEM_GIVE, code),
        "pool_pop": func("pool_pop", POOL_POP, code),
        "pump": func("pump", PUMP, code),
    }
    unknown = {k: v["unknown"] for k, v in fns.items() if v["unknown"]}
    helper_ev = helpers(code)
    unknown.update({"helper_"+k:v["cfg"]["unknown"] for k,v in helper_ev.items() if v["cfg"]["unknown"]})
    return {
        "schema": "okam.hi3861l.send_object_evidence.v1",
        "inputs": {"code": {"path": str(CODE), "sha256": isa.sha256_bytes(code), "size": len(code)}},
        "coordinates": {"base": f"0x{BASE:08x}", "image_to_runtime": "runtime = 0x40d3c0 + image_offset"},
        "functions": fns,
        "sites": sites,
        "object_fields": field_table(code),
        "node_fields": node_table(code),
        "allocation_model": {
            "call_chain": ["0x48d0de -> 0x46295e", "0x46295e -> 0x4836a4(len+0x1f)", "0x4836a4 adds 0x40", "0x483698 -> 0x483606"],
            "buffer_size_formula": "len + 0x1f + 0x40 = len + 0x5f",
            "headroom": "0x40 added to obj[0x54] and obj[0x18]; cursor aligned to 0x20",
            "fields_initialized": {
                "0x50": "allocated buffer pointer",
                "0x54": "same pointer, then +0x40 and align",
                "0x18": "0, then +0x40 and align",
                "0x1c": "allocated buffer size",
                "0x0c": "0 via object memset; setup adds len",
            },
        },
        "send_flow": {
            "entry": "0x48d09e",
            "length_check": "1 <= len <= 0x5dc (a5=a1-1; a4=0x5db; bgeu)",
            "copy": {
                "confidence": "L2 call/arguments; L1 byte-copy behavior until ROM/compatible-source evidence",
                "synchronous_copy_assumption": "Direct call occurs before queue; if helper synchronously copies count bytes and returns normally, stack lifetime is safe",
                "call": "0x48d0fc -> 0x3fb822",
                "args": {"a0": "*(u32*)(obj+0x54)", "a1": "len", "a2": "input buffer", "a3": "len"},
                "copy_return": "discarded; a0 is subsequently overwritten by the headroom getter at0x48d10a",
            },
            "pointer_adjust": {
                "addr": "0x48d10c..0x48d12e",
                "formula": "obj[0x54] = obj[0x54] - get_headroom(); obj[0x0c] = G + old_obj[0x0c]; a0 still holds G",
                "getter": "0x48d408 -> *(u8*)0xe0be0; static image byte 0x40",
            },
            "node": {
                "call": "0x48d140 -> 0x48cf8e(obj, 0, 0)",
                "node0": "obj[0x54]",
                "node4": "align_up(obj[0x0c],32) for constructor flag0",
                "node10": "obj",
                "node14": "0",
            },
            "queue_call": {"addr": "0x48d14e", "call": "0x48dc24(node, len, options)"},
        },
        "header": header_model(code),
        "queue": queue_model(code),
        "symbolic_model": symbolic_model(code),
        "helpers": helper_ev,
        "sparse_memory": sparse_memory(code),
        "checks": {
            "code_sha256": isa.sha256_bytes(code) == CODE_SHA,
            "sites_exact": all(v["ok"] for v in sites.values()),
            "no_unknown_in_analyzed_functions": not unknown,
            "send_copy_uses_54": get_insn(code, 0x48D0F4)["text"] == "c.lw a0, 0x54(s0)",
            "headroom_is_40": (
                get_insn(code, 0x4836B4)["_operands"][-1]["imm"] == 0x40
                and get_insn(code, 0x4836BC)["_operands"][-1]["imm"] == 0x40
            ),
            "capacity_formula": symbolic_model(code)["capacity"] == "L + 0x5f bytes",
            "header_version_101e4000": header_model(code)["examples"]["version_len4_seq0"]["header_hex"] == "101e4000",
            "header_wakeup_101e2000": header_model(code)["examples"]["wakeup_len2_seq0"]["header_hex"] == "101e2000",
            "header_G24_10104000": header_model(code)["examples"]["formula_G24_len4_seq0"]["header_hex"] == "10104000",
            "headroom_setter_is_24": get_insn(code, 0x48DBDE)["text"] == "addi a0, zero, 0x24",
            "queue_condition_documented": "status == 5" in queue_model(code)["branch"]["queue_condition"],
            "queue_status_branch": set(fns["queue"]["blocks"][2]["successors"]) == {"0x0048dc56", "0x0048dc4c"},
            "queue_flag_branch": set(fns["queue"]["blocks"][3]["successors"]) == {"0x0048dc76", "0x0048dc56"},
            "helper_reset_status_1": get_insn(code, 0x422440)["text"] == "bne s1, a5, 0x52",
            "reset_reads_e1c80": get_insn(code, 0x42244A)["text"] == "c.lw a5, 4(a5)",
            "channel_table_pointer": get_insn(code, 0x48D1A6)["text"] == "l.li a1, 0x000e0bbc",
            "channel_table_store": get_insn(code, 0x48DCCC)["text"] == "c.sw a1, 0(s0)",
        },
        "coverage": {
            "send": "reachable CFG in 0x48d09e..0x48d15c",
            "header": "reachable CFG in 0x48d436..0x48d4c8",
            "queue": "reachable CFG in 0x48dc24..0x48dc92",
            "last_proven_station": "node appended to 0xeb2b0 and semaphore given; no on-wire frame",
        },
        "limitations": [
            "Success path depends on inferred ROM allocator/memset/copy/compiler helper ABIs; no runtime copy completion was observed.",
            "No runtime trace or RAM dump.",
            "Copy-like0x3fb822 is outside image; synchronous byte-copy semantics, return handling and ABI remain assumptions. This analyzer does not reproduce the historical 527-sites count.",
            "obj[0x0c]=L+G and node[4]=align_up(L+G,32) on this send path; downstream consumer meaning is open.",
            "Queue status==5 / 0xebcfc branch meaning is inferred from control flow, not named constants.",
            "The 4-byte header is a local pending-queue header, not proven to be the on-wire header.",
            "Consumer that combines header and payload was not closed; no wire frame claim.",
        ],
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--code", default=str(CODE))
    ap.add_argument("--json", default=str(OUT))
    ap.add_argument("--helpers", default=str(HELPERS))
    ap.add_argument("--asm", default=str(ASM))
    ap.add_argument("--force-check-failure", action="store_true")
    args = ap.parse_args(argv)
    code = Path(args.code).read_bytes()
    ev = analyze(code)
    checks = dict(ev["checks"])
    if args.force_check_failure:
        checks["forced_failure"] = False
    ev["checks"] = checks
    Path(args.json).write_text(json.dumps(ev, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    Path(args.helpers).write_text(json.dumps({
        "schema": "okam.hi3861l.helper_evidence.v1",
        "code_sha256": CODE_SHA,
        "helpers": ev["helpers"],
        "globals": ev["sparse_memory"],
    }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    Path(args.asm).write_text(asm_text(ev["functions"]), encoding="utf-8")
    print(f"code sha256: {ev['inputs']['code']['sha256']}")
    print(f"send blocks: {len(ev['functions']['send']['blocks'])}; header blocks: {len(ev['functions']['header']['blocks'])}")
    print(f"queue condition: {ev['queue']['branch']['queue_condition']}")
    print(f"header version L4: {ev['header']['examples']['version_len4_seq0']['header_hex']}")
    print(f"checks: {json.dumps(checks, sort_keys=True)}")
    print(f"json: {args.json}")
    print(f"helpers: {args.helpers}")
    print(f"asm: {args.asm}")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
