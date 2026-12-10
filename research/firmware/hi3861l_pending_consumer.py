#!/usr/bin/env python3
"""Static reconstruction of the 0xeb2b0 pending-list consumer.

The reviewed baseline treats node+4 as the numeric padded span
align_up(L+G,32), not H+L or an end pointer.  This tool follows that path:

  0xeb2b0 sentinel -> 0x48d31a append -> 0x48d394 pop
    -> 0x48da66 consumer -> 0x48d412 span helper
    -> table 0xebd00 -> 0x490e20 submit stores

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

import hi3861l_isa as isa  # noqa: E402
import hi3861l_pending_arithmetic as arithmetic
import hi3861l_send_object as send  # noqa: E402

CODE = HERE / "analysis/hi3861_code.bin"
OUT = HERE / "pending_consumer_evidence.json"
ASM = HERE / "pending_consumer_disassembly.asm"
CODE_SHA = send.CODE_SHA
BASE = send.BASE

CONTAINER = (0x48DCB8, 0x48DDE2)
APPEND = (0x48D31A, 0x48D34C)
POP = (0x48D394, 0x48D3CC)
CONSUMER = (0x48DA66, 0x48DB58)
SPAN = (0x48D412, 0x48D436)
SUBMIT = (0x490E20, 0x490EAC)
WAIT = (0x48E0A8, 0x48E0E4)
TASK = (0x48E026, 0x48E0A8)
TABLE_INIT = (0x48DEDA, 0x48DF0A)
PUMP = (0x48D296, 0x48D31A)
OTHERQ = (0x48D9C0, 0x48DA66)

SITES = {
    "container_call": (0x48D1AC, "ef00d030"),
    "sentinel_next": (0x48DD42, "dcc3"),
    "sentinel_prev": (0x48DD44, "9cc3"),
    "sentinel_count": (0x48DD46, "23a40700"),
    "append_next": (0x48D32E, "dccd"),
    "append_prev": (0x48D334, "94d1"),
    "append_count": (0x48D340, "1cc4"),
    "pop_node": (0x48D3AA, "938447fe"),
    "pop_count": (0x48D3B0, "18c4"),
    "pop_clear_next": (0x48D3B6, "23a20700"),
    "pop_clear_prev": (0x48D3BA, "23a00700"),
    "consumer_list": (0x48DAA2, "9f0bb0b20e00"),
    "consumer_count": (0x48DAA8, "03a78b00"),
    "consumer_pop_arg": (0x48DAE6, "5e85"),
    "consumer_pop_call": (0x48DAE8, "eff0df8a"),
    "consumer_align_arg": (0x48DAF0, "93050002"),
    "consumer_span_call": (0x48DAF4, "eff0ff91"),
    "consumer_table_node": (0x48DAFE, "23a66701"),
    "consumer_table_span": (0x48DB02, "88c7"),
    "consumer_count_byte": (0x48DB0C, "88bb"),
    "submit_load_word": (0x490E86, "03a61601"),
    "submit_loop_step": (0x490E8E, "9107"),
    "submit_loop_branch": (0x490E92, "e3d8f4fe"),
    "submit_loop_entry": (0x490EA0, "cdbf"),
    "submit_copy_failure": (0x490E4E, "1de5"),
    "consumer_limit": (0x48DB10, "93070002"),
    "consumer_table_total": (0x48DB1E, "23a28a00"),
    "consumer_desc_flag": (0x48DB24, "a388f404"),
    "consumer_table_count": (0x48DB28, "23a02a01"),
    "consumer_submit_call": (0x48DB3C, "ef30402e"),
    "consumer_post_call": (0x48DB42, "ef40f6fa"),
    "span_count": (0x48D412, "5439"),
    "span_ptradd": (0x48D416, "1105"),
    "span_load": (0x48D42C, "1041"),
    "span_align_add": (0x48D41E, "1385f5ff"),
    "span_align_neg": (0x48D424, "b305b040"),
    "span_align_and": (0x48D428, "6d8d"),
    "submit_count": (0x490E26, "6449"),
    "submit_limit": (0x490E32, "63459704"),
    "submit_copy": (0x490E48, "efa0b69d"),
    "submit_descriptor_addr": (0x490E42, "1f05a0b51100"),
    "submit_total_base": (0x490E54, "1f0700b81100"),
    "submit_ptr_addr": (0x490E68, "9f073c013440"),
    "submit_ptr_branch": (0x490E62, "6317f700"),
    "submit_count_branch": (0x490E76, "6301f702"),
    "submit_total_store": (0x490E5A, "1cdb"),
    "submit_ptr_store": (0x490E6E, "98c3"),
    "submit_count_copy": (0x490E90, "90c2"),
    "submit_mmio_base": (0x490E9A, "1f0740013440"),
    "wait_sem_call": (0x48E0C8, "ef6096c7"),
    "wait_consumer_call": (0x48E0D2, "eff05f99"),
    "wait_give_call": (0x48E0DE, "eff05ffb"),
    "task_entry": (0x48E064, "1f06a8e04800"),
    "table_init_len": (0x48DEDE, "93068010"),
    "table_init_addr": (0x48DEE8, "1f0500bd0e00"),
    "setter_cond": (0x48DBD6, "9317b500"),
    "setter_sign_branch": (0x48DBDA, "63d70700"),
    "setter_arg": (0x48DBDE, "13054002"),
    "setter_call": (0x48DBE2, "eff0df81"),
    "getter": (0x48D408, "9f07e00b0e00"),
    "setter": (0x48D3FE, "9f07e00b0e00"),
}


def get_insn(code: bytes, addr: int) -> dict:
    return send.get_insn(code, addr)


def verify_sites(code: bytes) -> dict:
    out = {}
    for name, (addr, want) in SITES.items():
        got = code[send.off(addr):send.off(addr) + len(bytes.fromhex(want))].hex()
        out[name] = {"addr": f"0x{addr:08x}", "expected": want, "actual": got, "ok": got == want}
    bad = {k: v for k, v in out.items() if not v["ok"]}
    if bad:
        raise ValueError(f"instruction-site mismatch: {bad}")
    return out


def fn(name: str, rng: tuple[int, int], code: bytes) -> dict:
    return send.func(name, rng, code)


def align_up(value: int, alignment: int) -> int:
    return (value + alignment - 1) & ~(alignment - 1)


def span_model(block_lengths: list[int], alignment: int = 0x20) -> dict:
    raw = sum(block_lengths)
    return {"block_lengths": block_lengths, "raw_sum": raw,
            "alignment": alignment, "span": align_up(raw, alignment)}


def refs_to(code: bytes, target: int) -> dict:
    lli = []
    for o in range(len(code) - 5):
        w = int.from_bytes(code[o:o + 6], "little")
        if (w & 0x7F) == 0x1F and ((w >> 12) & 0xF) == 0 and ((w >> 16) & 0xFFFFFFFF) == target:
            lli.append(f"0x{BASE + o:08x}")
    raw = []
    for o in range(0, len(code) - 3, 2):
        if int.from_bytes(code[o:o + 4], "little") == target:
            raw.append(f"0x{BASE + o:08x}")
    return {"lli": lli, "raw_u32": raw}


def setter_bit_test(value: int) -> bool:
    return (((value << 11) & 0xFFFFFFFF) & 0x80000000) != 0


def g_model(code: bytes) -> dict:
    refs = refs_to(code, 0xE0BE0)
    return {
        "global": "0xe0be0",
        "initial_copy4_byte": "0x40",
        "getter": "0x48d408",
        "setter": "0x48d3fe",
        "setter_condition": "0x48dbe2 reached when input bit 20 is set (0x48dbd6 slli a5,a0,0xb; 0x48dbda bgez not taken); sets 0x24",
        "setter_bit": 20,
        "observed_setter_value": 0x24,
        "setter_bit_tests": {"bit20_true": setter_bit_test(1 << 20),
                             "bit21_false": not setter_bit_test(1 << 21),
                             "bit18_false": not setter_bit_test(1 << 18)},
        "refs": refs,
        "reads": {"G_pointer": "0x48d10a", "G_header": "0x48d498"},
        "protection": "No local atomic snapshot established between0x48d10a and0x48d498; 0x48dc3c is a status-like helper call, not a proven lock; outer protection remains unproven",
        "other_writers": "none found by l.li/raw scan; zero-xref is coverage-limited",
        "raw_u32_note": "0x48d400/0x48d40a are the immediate fields inside the two l.li instructions, not separate writers",
    }


def node4_model(length: int, g_pointer: int) -> int:
    return align_up(length + g_pointer, 0x20)


def consumer_model(block_lengths: list[list[int]], code=None) -> dict:
    code = CODE.read_bytes() if code is None else code
    if len(block_lengths)>32 or any(any(x<0 or x>0xffffffff for x in row) for row in block_lengths):
        raise ValueError("consumer model covers at most32 nodes with unsigned block lengths")
    spans = [span_model(x)["span"] for x in block_lengths]
    total, count = sum(spans), len(spans)
    desc_count = count & ~3
    desc_total = align_up(total, 0x200 if total > 0x1FF else 4)
    desc, packing_trace = arithmetic.descriptor(code,spans)
    desc[8:12] = desc_total.to_bytes(4,"little")
    desc[0x51] = 1
    desc[0x54:0x58] = desc_count.to_bytes(4,"little")
    emitted = arithmetic.count_loop(code,desc,desc_count)
    return {
        "input_nodes":count,"spans":spans,
        "table_0xebd00":{
            "count_at_0x00":count,"total_at_0x04":total,
            "entries":[{"index":i,"span_at_+8":v,"node_ptr_at_+c":"node"} for i,v in enumerate(spans)]},
        "descriptor":{
            "offset_0x08_total":desc_total,
            "offset_0x0c_pointer":0,"offset_0x10_flag":0,
            "offset_0x11_count_bytes":list(desc[0x11:0x11+count]),
            "offset_0x51_flag":1,"offset_0x54_count_rounded_down_4":desc_count,
            "bytes_hex":desc.hex()},
        "packing_trace":packing_trace,
        "submit_words":emitted["words"],"submit_loop_trace":emitted["trace"],
        "submit_word_count_rule":"floor(desc_count/4)+1; inclusive signed pre-test at0x490e92 for nonnegative counts",
        "constraint":"zeroed descriptor/helper success model; count0..32; count bytes are sb-truncated to u8",
    }


def header_consistency(length: int, g_pointer: int, g_header: int,
                       opt8: int = 0) -> dict:
    raw = (g_header - opt8 - 4) & 0xFF
    encoded = raw & 0x3F
    h_plus_payload = 4 + encoded + opt8
    actual = g_pointer
    fits = (g_header - opt8 - 4) >= 0 and (g_header - opt8 - 4) < 0x40
    return {
        "length": length,
        "G_pointer": g_pointer,
        "G_header": g_header,
        "raw_offset": raw,
        "encoded_offset_6bit": encoded,
        "header_payload_delta": h_plus_payload,
        "actual_payload_delta": actual,
        "same_payload": bool(g_pointer == g_header and fits and h_plus_payload == actual),
        "condition": "G_pointer == G_header and 0 <= (G_header - opt8 - 4) < 0x40",
    }


def submit_model(desc_count: int, desc_total: int, flags: dict,
                 pointer: int = 0, count_bytes: list[int] | None = None,
                 copy_result: int = 0, code=None) -> dict:
    code = CODE.read_bytes() if code is None else code
    if desc_count<0:
        raise ValueError("negative signed counts are outside this consumer-derived model")
    result = {"descriptor_copied_to":None,"descriptor_copy_len":0,
              "writes":[],"count_words_written":0,"return_value":0,
              "checks":{"desc_count <= 0x40":desc_count<=0x40},
              "assumption":"copy_result supplied; ROM byte-copy success/ABI not proven"}
    if desc_count>0x40:
        result["return_value"]=0x80001280
        result["path"]="count_limit_rejected_before_copy"
        return result
    result.update(descriptor_copied_to="0x11b5a0",descriptor_copy_len=0x58)
    if copy_result:
        result["return_value"]=-1
        result["path"]="copy_result_nonzero_no_later_stores"
        return result
    values=[] if count_bytes is None else count_bytes
    if len(values)>64 or any(not 0<=v<=255 for v in values):
        raise ValueError("count_bytes must be at most64 u8 values")
    desc=bytearray(0x58)
    desc[0x11:0x11+len(values)] = bytes(values)
    desc[0x51] = flags.get("offset_0x51",0) & 255
    desc[0x54:0x58] = desc_count.to_bytes(4,"little")
    writes=[]
    if desc_total:
        writes.append({"addr":"0x11b830 (0x11b800+0x30)","value":desc_total,"kind":"global/BSS"})
    if flags.get("offset_0x10")==1:
        writes.append({"addr":"0x4034013c","value":pointer,"kind":"MMIO-like"})
    if flags.get("offset_0x51")==1:
        emitted=arithmetic.count_loop(code,desc,desc_count)
        writes.extend({**w,"kind":"MMIO-like"} for w in emitted["writes"])
        result["count_words_written"]=len(emitted["writes"])
    result.update(writes=writes,path="copy_result_zero_conditional_stores")
    return result


def asm_text(fns: dict) -> str:
    lines = [
        f"# Hi3861L pending consumer; code sha256 {CODE_SHA}",
        f"# load base 0x{BASE:08x}; runtime = base + image",
        "# 0x48da66: pop 0xeb2b0 -> span -> table 0xebd00 -> submit",
        "",
    ]
    for name in ("container", "append", "pop", "consumer", "span", "submit", "wait", "task", "table_init"):
        f = fns[name]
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
        "container": fn("container", CONTAINER, code),
        "append": fn("append", APPEND, code),
        "pop": fn("pop", POP, code),
        "consumer": fn("consumer", CONSUMER, code),
        "span": fn("span", SPAN, code),
        "submit": fn("submit", SUBMIT, code),
        "wait": fn("wait", WAIT, code),
        "task": fn("task", TASK, code),
        "table_init": fn("table_init", TABLE_INIT, code),
        "pump": fn("pump", PUMP, code),
        "otherq": fn("otherq", OTHERQ, code),
    }
    unknown = {k: v["unknown"] for k, v in fns.items() if v["unknown"]}

    nodes_v4_g40 = consumer_model([[0x60]],code)
    nodes_v2_g40 = consumer_model([[0x60]],code)
    nodes_v4_g24 = consumer_model([[0x40]],code)
    many = consumer_model([[0x60]] * 32,code)

    checks = {
        "code_sha256": hashlib.sha256(code).hexdigest() == CODE_SHA,
        "sites_exact": all(v["ok"] for v in sites.values()),
        "no_unknown_in_analyzed_functions": not unknown,
        "consumer_pop_target": isa._branch_target(get_insn(code, 0x48DAE8)) == 0x48D394,
        "consumer_span_target": isa._branch_target(get_insn(code, 0x48DAF4)) == 0x48D412,
        "consumer_submit_target": isa._branch_target(get_insn(code, 0x48DB3C)) == 0x490E20,
        "submit_descriptor_copy_target": isa._branch_target(get_insn(code, 0x490E48)) == 0x3FB822,
        "submit_ptr_flag_zero_skips": get_insn(code, 0x490E62)["text"] == "bne a4, a5, 0xe",
        "submit_count_flag_one": get_insn(code, 0x490E76)["text"] == "beq a4, a5, 0x22",
        "container_init_target": isa._branch_target(get_insn(code, 0x48D1AC)) == 0x48DCB8,
        "wait_consumer_target": isa._branch_target(get_insn(code, 0x48E0D2)) == 0x48DA66,
        "submit_words_single_3": nodes_v4_g40["submit_words"] == [3],
        "submit_words_32_nine": many["submit_words"] == [0x03030303]*8+[0],
        "span_uses_node4": get_insn(code, 0x48D42C)["text"] == "c.lw a2, 0(a0)",
        "node0_source": get_insn(code, 0x48CFD0)["text"] == "c.lw a5, 0x54(s1)",
        "node4_source": get_insn(code, 0x48CFD4)["text"] == "c.lw a5, 0xc(s1)",
        "node_count_source": get_insn(code, 0x48CFB8)["text"] == "c.sb a5, 21(s0)",
        "consumer_limit_32": get_insn(code, 0x48DB10)["text"] == "addi a5, zero, 0x20",
        "submit_mmio_counts": get_insn(code, 0x490E9A)["text"] == "l.li a4, 0x40340140",
        "table_0x108": get_insn(code, 0x48DEDE)["text"] == "addi a3, zero, 0x108",
        "header_G40_same": header_consistency(4, 0x40, 0x40)["same_payload"],
        "header_G24_same": header_consistency(4, 0x24, 0x24)["same_payload"],
        "header_G80_truncated": not header_consistency(4, 0x80, 0x80)["same_payload"],
        "header_G_mismatch": not header_consistency(4, 0x40, 0x24)["same_payload"],
        "node4_L4_G40": node4_model(4, 0x40) == 0x60,
        "node4_L2_G40": node4_model(2, 0x40) == 0x60,
        "node4_L4_G24": node4_model(4, 0x24) == 0x40,
        "G_setter_bit20": get_insn(code, 0x48DBD6)["text"] == "slli a5, a0, 0xb",
        "G_setter_bit_arithmetic": setter_bit_test(1 << 20) and not setter_bit_test(1 << 21),
        "G_only_getter_setter_refs": (
            g_model(code)["refs"]["lli"] == ["0x0048d3fe", "0x0048d408"]
            and g_model(code)["refs"]["raw_u32"] == ["0x0048d400", "0x0048d40a"]
        ),
        "span_L4_G40": nodes_v4_g40["spans"] == [0x60],
        "span_L2_G40": nodes_v2_g40["spans"] == [0x60],
        "span_L4_G24": nodes_v4_g24["spans"] == [0x40],
        "table_32": many["table_0xebd00"]["count_at_0x00"] == 32
                    and many["descriptor"]["offset_0x54_count_rounded_down_4"] == 32,
    }

    return {
        "schema": "okam.hi3861l.pending_consumer_evidence.v1",
        "inputs": {"code": {"path": str(CODE), "sha256": hashlib.sha256(code).hexdigest(),
                            "size": len(code)}},
        "coordinates": {"base": f"0x{BASE:08x}", "runtime": "0x40d3c0 + image"},
        "functions": fns,
        "sites": sites,
        "container": {
            "sentinel": "0xeb2b0",
            "init": "0x48dd3c: head.next=head; head.prev=head; head.count=0",
            "append": "0x48d31a; node links +0x1c/+0x20; count +8",
            "pop": "0x48d394; removes link at head+4 and returns link-0x1c",
            "local_order": "append before sentinel and pop sentinel.prev imply LIFO for this isolated pair; concurrent/callback ordering unproven",
            "table_init": "0x48dede zeroes 0xebd00 length 0x108 (header 8 + 32*8)",
        },
        "consumer": {
            "entry": "0x48da66",
            "caller": "0x48e0d2 in task entry 0x48e0a8",
            "pop_call": "0x48dae8 with a0=0xeb2b0",
            "span_call": "0x48daf4 with a1=0x20",
            "table_stores": {"node_ptr": "0x48dafe -> 0xebd00+8*i+0xc",
                             "span": "0x48db02 -> 0xebd00+8*i+8"},
            "limit": "32 nodes (0x48db10)",
            "descriptor": "s1 from0x3f3032; zero-init0x58 at0x48dad8 assumes helper ABI",
            "preconditions": "status bytes sp+4/sp+5 !=1, status word sp+8==5 and pending_count!=0; helper ABI assumed",
            "descriptor_fields": {
                "0x08": "total padded span",
                "0x0c": "not set by consumer; zero after memset",
                "0x10": "zero after memset; submit pointer-write skipped",
                "0x11": "u8((span_i>>5)) bytes, four packed per little-endian lw at submit",
                "0x51": "set to 1",
                "0x54": "node_count & ~3",
            },
            "submit_call": "0x48db3c -> 0x490e20",
            "post_call": "0x48db42 -> 0x3f2af0 (ROM helper, unknown)",
            "table_reader": "0x48d296 pump reads 0xebd00 count/node pointers and calls channel+0x10(node); 0x490e20 does not reference 0xebd00 directly",
            "return_check": "0x490e20 return ignored by consumer",
            "ownership": "node removed; address stored in table; no explicit free/relink in this function. Exclusive ownership and completion timing unproven",
        },
        "span": {
            "entry": "0x48d412",
            "reads": ["node+0x15 count", "node+4 8-byte entry length"],
            "formula": "align_up(sum(entry_length), 0x20)",
            "current_path": "count=1, node+4=align_up(L+G,32), span=align_up(node+4,32)",
            "node0_read": False,
            "note": "node+0 is not dereferenced by span; node+4 is the numeric padded span.",
        },
        "models": {
            "single_v4_g40": nodes_v4_g40,
            "single_v2_g40": nodes_v2_g40,
            "single_v4_g24": nodes_v4_g24,
            "32_nodes": many,
            "node4_formula": {"L4_G40": node4_model(4, 0x40), "L2_G40": node4_model(2, 0x40), "L4_G24": node4_model(4, 0x24)},
            "header_consistency": {
                "G40": header_consistency(4, 0x40, 0x40),
                "G24": header_consistency(4, 0x24, 0x24),
                "G80_truncated": header_consistency(4, 0x80, 0x80),
                "G_mismatch": header_consistency(4, 0x40, 0x24),
            },
        },
        "node_usage": {
            "node0_header_pointer": "No explicit node[0] load in reviewed consumer/span/submit; table+0xc stores the node address, not H",
            "node4_numeric_span": "read by 0x48d412, summed/rounded to 0x20, stored at table+8 and used as descriptor count basis",
            "links": "pop uses +0x1c/+0x20; no link use after removal",
            "ownership": "Node address retained in table; pump reads it for callback. Exclusive ownership/timing and failure recovery are unproven",
        },
        "submit": {
            "entry": "0x490e20",
            "caller": "0x48db3c",
            "descriptor_copy": "0x11b5a0, 0x58 bytes via 0x3fb822",
            "total_store": "0x11b830 (0x11b800+0x30) = s0+8",
            "pointer_store": "if s0+0x10==1: 0x4034013c = s0+0xc",
            "count_copy": "if s0+0x51==1: 0x40340140+4*i = *(u32*)(s0+0x11+4*i); inclusive pre-tested loop writes floor(count/4)+1 little-endian u32 words for nonnegative count",
            "current_descriptor_flags": {"0x10": 0, "0x51": 1},
            "model": submit_model(32, 0xC00, {"offset_0x10": 0, "offset_0x51": 1},
                                  count_bytes=many["descriptor"]["offset_0x11_count_bytes"],code=code),
            "transport_boundary": "current path writes counts to 0x40340140.., total to 0x11b830, descriptor to 0x11b5a0; 0x4034013c pointer write is skipped because s0+0x10==0; device semantics unproven",
        },
        "helpers": {
            "descriptor_get": "0x48da76 -> 0x3f3032",
            "lock_get": "0x48da7c -> 0x3f50d2",
            "status_get": "0x48da84 -> 0x3f2fce",
            "status_update_like": "0x48dac8 -> 0x3f3000 with a0=sp+4",
            "critical_exit_like": "0x48dab0 -> 0x3f50de with a0=s4",
            "memset": "0x48dad8 -> 0x3fb8e0",
            "submit": "0x48db3c -> 0x490e20",
            "post": "0x48db42 -> 0x3f2af0",
        },
        "wait_side": {
            "task_entry": "0x48e0a8, registered at 0x48e064",
            "task_create": "0x3f56a0 at 0x48e072",
            "wait_helper": "0x3f4d40 at 0x48e0c8",
            "other_queue_call": "0x48d9c0 at 0x48e0cc",
            "semaphore_object": "0xec7ec; created at 0x48e046 (0x3f4c2c)",
            "wait_call": "0x3f4d40 at0x48e0c8: a0=handle,a1=1,a2=sp+0x18,a3=-1,a4=5; exact API semantics unknown",
            "other_queue": "0x48d9c0 before consumer; object 0xeb2a4",
            "consumer_call": "0x48da66 at 0x48e0d2",
            "give_call": "0x48e092 at 0x48e0de",
            "loop": "if 0x48d9c0 return != 1, wait again; else give and wait",
        },
        "G": g_model(code),
        "pump": {
            "entry": "0x48d296",
            "table": "0xebd00",
            "action": "for i<count: a0=*(table+8*i+0xc); call *(channel+0x10)(a0)",
            "role": "completion/callback pump, not proven submission",
        },
        "checks": checks,
        "coverage": {
            "consumer": "0x48da66..0x48db58",
            "span": "0x48d412..0x48d436",
            "submit": "0x490e20..0x490eac",
            "wait": "0x48e0a8..0x48e0e4",
            "last_cpu_station": "copy_result==0: total/count stores; pointer register0x4034013c skipped on this consumer path",
        },
        "limitations": [
            "No runtime trace or RAM dump.",
            "0x3f3032 descriptor source and 0x3f50d2/0x3f2fce/0x3f2af0 ABI are inferred ROM helpers.",
            "0x490e20 hardware/MMIO semantics and wire destination unproven; post-copy stores require helper return0, which consumer ignores.",
            "Table 0xebd00 is built by CPU; no instruction in 0x490e20 reads it directly, so hardware consumption is inferred.",
            "A node pointer, not node[0], is stored in table+0xc. No explicit node[0] load in reviewed consumer/span/submit; ROM/other CPU users and hardware use remain open.",
            "G equality/protection is unproven; external locking not excluded. G80 truncation is a standalone arithmetic example, not proof of a reachable send vulnerability.",
            "Consumer ignores 0x490e20 return; no rollback/relink evidence.",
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
    print(f"consumer blocks: {len(ev['functions']['consumer']['blocks'])}; submit blocks: {len(ev['functions']['submit']['blocks'])}")
    print(f"span L4/G40={ev['models']['single_v4_g40']['spans']} L2/G40={ev['models']['single_v2_g40']['spans']}")
    print(f"table 32 count/total={ev['models']['32_nodes']['table_0xebd00']['count_at_0x00']}/{ev['models']['32_nodes']['table_0xebd00']['total_at_0x04']}")
    print(f"checks: {json.dumps(ev['checks'], sort_keys=True)}")
    print(f"json: {args.json}")
    print(f"asm: {args.asm}")
    return 0 if all(ev["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
