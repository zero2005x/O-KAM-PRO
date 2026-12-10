#!/usr/bin/env python3
"""Static response-path evidence for three Hi3861L command handlers.

Handlers:
  * cmd_get_wifi_version  entry 24 -> image 0xea42 / runtime 0x41be02
  * cmd_get_wakeup_reason entry 20 -> image 0xe8ce / runtime 0x41bc8e
  * cmd_get_reset_flag    entry 31 -> image 0xeacc / runtime 0x41be8c

The 48-bit slots are decoded with the commit-pinned Huawei HCC ``l.li``
encoding, not skipped.  The output separates:

  observed bytes        bytes/constants in the image
  decoded semantics     instruction-level data flow
  inferred protocol     host-side meaning / framing, not live-observed
  runtime observed      empty (no device or RAM/ROM trace in this round)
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
import hi3861l_dispatcher as disp  # noqa: E402

CODE = HERE / "analysis/hi3861_code.bin"
ENCODER = HERE / "rootfs_extract/usr/bin/encoder"
OUT = HERE / "response_evidence.json"
SAMPLES = HERE / "response_samples.json"
OUT_ASM = HERE / "response_disassembly.asm"
CODE_SHA256 = disp.CODE_SHA256
ENCODER_SHA256 = disp.ENCODER_SHA256
BASE = disp.BASE

VERSION = {"index": 24, "image": 0xEA42, "runtime": 0x41BE02, "end_runtime": 0x41BE8C}
WAKEUP = {"index": 20, "image": 0xE8CE, "runtime": 0x41BC8E, "end_runtime": 0x41BD30}
RESET = {"index": 31, "image": 0xEACC, "runtime": 0x41BE8C, "end_runtime": 0x41BEDE}

SEND_WRAPPER = {"runtime": 0x41B900, "image": 0xE540, "end_runtime": 0x41B90C}
SEND_PAYLOAD = {"runtime": 0x48D09E, "image": 0x7FCDE}
SAVE_HELPER = 0x3FA844
RESTORE_HELPER = 0x3FA868
STACK_GUARD = 0x11D7C0


def s32(v: int) -> int:
    return v - 0x100000000 if v & 0x80000000 else v


def cstr(code: bytes, runtime: int) -> str | None:
    off = runtime - BASE
    if not (0 <= off < len(code)):
        return None
    end = code.find(b"\x00", off)
    if end < 0:
        return None
    return code[off:end].decode("ascii", "replace")


def dis(start: int, end: int, code: bytes) -> list[dict]:
    return [isa.public_insn(x) for x in isa.disassemble(code, start - BASE, end - BASE, BASE)]


def find(insns: list[dict], addr: int) -> dict:
    for x in insns:
        if x["addr"] == addr:
            return x
    raise KeyError(hex(addr))


def jal_target(ins: dict) -> int | None:
    if ins.get("mnemonic") not in ("jal", "c.jal"):
        return None
    # last _operands was stripped; parse the relative immediate from text
    parts = ins["text"].split()
    if not parts:
        return None
    try:
        rel = int(parts[-1], 0)
    except ValueError:
        return None
    return (ins["addr"] + rel) & 0xFFFFFFFF


def lli_slots(insns: list[dict], code: bytes) -> list[dict]:
    out = []
    for x in insns:
        if x.get("kind") == "lli":
            out.append({
                "addr": f"0x{x['addr']:08x}",
                "image_offset": f"0x{x['image_offset']:x}",
                "bytes": x["bytes"],
                "rd": x["rd_name"],
                "imm": x["imm_hex"],
                "target_string": cstr(code, x["imm"]),
                "text": x["text"],
            })
    return out


def verify_identity(code: bytes, enc: bytes) -> dict:
    return {
        "code_sha256": isa.sha256_bytes(code),
        "code_sha256_expected": CODE_SHA256,
        "code_sha256_ok": isa.sha256_bytes(code) == CODE_SHA256,
        "encoder_sha256": isa.sha256_bytes(enc),
        "encoder_sha256_ok": isa.sha256_bytes(enc) == ENCODER_SHA256,
        "image_size": len(code),
        "image_size_ok": len(code) == disp.IMAGE_SIZE,
    }


def require_instructions(insns: list[dict], expected: dict[int, str]) -> None:
    """Fail closed when an instruction underlying a derived claim changes."""
    for addr, text in expected.items():
        actual = find(insns, addr)["text"]
        if actual != text:
            raise ValueError(f"instruction mismatch at {addr:#x}: {actual!r} != {text!r}")


def last_immediate(ins: dict) -> int:
    return int(ins["text"].rsplit(",", 1)[-1].strip(), 0)


def version_evidence(code: bytes, table: list[dict]) -> dict:
    insns = dis(VERSION["runtime"], VERSION["end_runtime"], code)
    assert not any(x["unknown"] for x in insns)
    e = table[VERSION["index"]]
    assert e["index_field"] == 24 and e["handler_image_offset"] == "0xea42"

    # Static buffer construction: sb a0,8(sp); sh 0x680a,9(sp); sb 0xa6,11(sp)
    lui = find(insns, 0x41BE16)
    addi = find(insns, 0x41BE18)
    sh = find(insns, 0x41BE1C)
    neg = find(insns, 0x41BE24)
    sb_type = find(insns, 0x41BE10)
    sb_patch = find(insns, 0x41BE2E)
    len_ins = find(insns, 0x41BE6C)
    ptr_ins = find(insns, 0x41BE6E)
    send = find(insns, 0x41BE70)
    send_target = jal_target(send)
    seqz = find(insns, 0x41BE7A)

    require_instructions(insns, {
        0x41BE10: "sb a0, 8(sp)", 0x41BE16: "c.lui a5, 7",
        0x41BE18: "addi a5, a5, -0x7f6", 0x41BE1C: "sh a5, 9(sp)",
        0x41BE24: "addi a5, zero, -0x5a", 0x41BE2E: "sb a5, 0xb(sp)",
        0x41BE6C: "c.li a1, 4", 0x41BE6E: "c.addi4spn a0, sp, 8",
    })
    if send_target != SEND_WRAPPER["runtime"]:
        raise ValueError("version send target mismatch")
    hi = ((last_immediate(lui) << 12) + last_immediate(addi)) & 0xFFFFFFFF
    low_byte = last_immediate(neg) & 0xFF
    # Derived bytes, not a runtime capture.
    payload = [e["index_field"] & 0xFF, hi & 0xFF, (hi >> 8) & 0xFF, low_byte]
    return {
        "handler": {
            "index": VERSION["index"],
            "image": f"0x{VERSION['image']:x}",
            "runtime": f"0x{VERSION['runtime']:08x}",
            "end_runtime": f"0x{VERSION['end_runtime']:08x}",
            "name": e["name"],
            "name_ptr": e["name_ptr"],
            "handler_ptr": e["handler_ptr"],
            "descriptor_offset": f"0x{disp.TABLE_RAM + VERSION['index'] * disp.ENTRY_SIZE:08x}",
        },
        "instructions": insns,
        "lli_slots": lli_slots(insns, code),
        "logging": {
            "module_string": cstr(code, 0x493320),
            "function_string": cstr(code, 0x493064),
            "format_string": cstr(code, 0x4931AC),
            "strrchr_like_calls": [0x41BE32, 0x41BE44],
            "strrchr_like_target": "0x3fb794",
            "log_call": "0x3fa4ac",
            "version_args": [10, 104, 166],
            "name_semantics_note": "descriptor name is cmd_get_wifi_version; the log function string is app_cmd_get_system_version. This is an observed naming/alias mismatch.",
            "note": "The two 0x3fb794 calls are duplicate strrchr(module,'/') uses from the logging macro; a7=result+1 is the basename. Exact ROM symbol identity not proven.",
        },
        "stack_frame": {
            "entry_save_helper": f"0x{SAVE_HELPER:08x}",
            "epilogue_restore_helper": f"0x{RESTORE_HELPER:08x}",
            "local_adjust": -16,
            "local_adjust_insn": find(insns, 0x41BE0E)["text"],
            "guard_load": "lw a5, 0x7c0(s0) with s0=0x11d000 -> 0x11d7c0",
            "guard_store": find(insns, 0x41BE14)["text"],
            "guard_check": find(insns, 0x41BE7E)["text"],
            "stack_chk_fail": "0x3f61b8",
            "buffer_start": "sp+8",
            "buffer_len": 4,
            "buffer_overlaps_guard": False,
            "save_helper_saved_registers": "unknown; helper is outside the code slice (ROM). The handler itself does not store ra/s0.",
            "callee_effects": [
                "strrchr-like calls and log call are caller-saved clobbering; the incoming a0 is already saved at sp+8 before them.",
                "send wrapper may clobber a0-a7/t0-t6; the return value is consumed by seqz after the call.",
                "The guard word is checked after send; mismatch jumps to 0x3f61b8.",
            ],
        },
        "buffer_construction": [
            {"addr": "0x41be10", "insn": sb_type["text"], "effect": "sp+8 = incoming a0 (type/index)"},
            {"addr": "0x41be16", "insn": lui["text"], "effect": "a5 = 0x7000"},
            {"addr": "0x41be18", "insn": addi["text"], "effect": f"a5 = 0x{hi:08x}"},
            {"addr": "0x41be1c", "insn": sh["text"], "effect": "sp+9..10 = 0x0a,0x68"},
            {"addr": "0x41be24", "insn": neg["text"], "effect": f"a5 = 0x{low_byte:02x} (0xa6)"},
            {"addr": "0x41be2e", "insn": sb_patch["text"], "effect": "sp+11 = 0xa6"},
        ],
        "payload": {
            "application_bytes_hex": bytes(payload).hex(),
            "application_bytes": payload,
            "length": last_immediate(len_ins),
            "length_instruction": len_ins["text"],
            "pointer_instruction": ptr_ins["text"],
            "type_byte": 24,
            "type_source": (
                "dispatcher 0x41ca12 lbu a0,0(s2) loads entry+0; entry 24's "
                "index field is 24.  The handler stores that a0 at sp+8."
            ),
            "version": {"major": 10, "minor": 104, "patch": 166},
        },
        "send_call": {
            "site": "0x41be70",
            "insn": send["text"],
            "target": f"0x{send_target:x}" if send_target else None,
            "target_image": f"0x{send_target - BASE:x}" if send_target else None,
            "a0": "sp+8 (buffer)",
            "a1": 4,
            "return_transform": seqz["text"],
            "status_inference": "seqz makes a 0 return become 1; likely success=1/error=0, but the wrapper's polarity is not independently proven.",
        },
        "send_wrapper": {
            "runtime": f"0x{SEND_WRAPPER['runtime']:08x}",
            "image": f"0x{SEND_WRAPPER['image']:x}",
            "instructions": dis(SEND_WRAPPER["runtime"], SEND_WRAPPER["end_runtime"], code),
            "payload_send_target_resolved": "0x48d09e",
            "payload_send_runtime": f"0x{SEND_PAYLOAD['runtime']:08x}",
            "payload_send_image": f"0x{SEND_PAYLOAD['image']:x}",
            "payload_send_note": (
                "0x48d09e validates 1 <= len <= 0x5dc, allocates/copies the "
                "payload, and reaches 0x48dc24.  The copy destination is "
                "*(object+0x54), this is a pointer field, not evidence of payload placement or a 0x54-byte prefix; "
                "wire framing is not proven."
            ),
        },
    }


def wakeup_evidence(code: bytes, table: list[dict]) -> dict:
    insns = dis(WAKEUP["runtime"], WAKEUP["end_runtime"], code)
    assert not any(x["unknown"] for x in insns)
    require_instructions(insns, {
        0x41BC9C: "c.mv s3, a0", 0x41BD08: "c.li a1, 2",
        0x41BD0A: "c.addi4spn a0, sp, 8", 0x41BD0C: "sb s3, 8(sp)",
        0x41BD10: "sb s0, 9(sp)",
    })
    if jal_target(find(insns, 0x41BD14)) != SEND_WRAPPER["runtime"]:
        raise ValueError("wakeup send target mismatch")
    e = table[WAKEUP["index"]]
    assert e["index_field"] == 20 and e["handler_image_offset"] == "0xe8ce"
    return {
        "handler": {
            "index": WAKEUP["index"], "image": f"0x{WAKEUP['image']:x}",
            "runtime": f"0x{WAKEUP['runtime']:08x}", "end_runtime": f"0x{WAKEUP['end_runtime']:08x}",
            "name": e["name"], "handler_ptr": e["handler_ptr"],
        },
        "instructions": insns,
        "lli_slots": lli_slots(insns, code),
        "reason_path": {
            "get_reason_call": "0x41bca0 -> 0x421836",
            "table_base": find(insns, 0x41BCAE)["text"],
            "table_load": find(insns, 0x41BCB6)["text"],
            "table_runtime": "0x492f30",
            "lookup_index": "returned_code - 1, accepted only when <= 14",
            "post_lookup_adjust": [
                find(insns, 0x41BCB8)["text"],
                find(insns, 0x41BCBE)["text"],
                "only if unsigned(s0-12)<=6 (s0 in12..18): call0x424ae4; if result!=6, s0-=10",
            ],
            "semantics": "reason byte is produced by this block; the in-image callee's return-code meaning is not proven.",
        },
        "buffer": {
            "type_store": find(insns, 0x41BD0C)["text"],
            "reason_store": find(insns, 0x41BD10)["text"],
            "length": 2,
            "length_instruction": find(insns, 0x41BD08)["text"],
            "application_bytes_hex": "14??",
            "type_byte": 20,
            "reason_byte": "unknown/dynamic",
        },
        "send_call": {
            "site": "0x41bd14",
            "insn": find(insns, 0x41BD14)["text"],
            "target": "0x41b900",
            "a1": 2,
            "a0": "sp+8",
        },
        "status": "partial: type and length are static; reason value depends on an in-image call and table byte.",
    }


def reset_evidence(code: bytes, table: list[dict]) -> dict:
    insns = dis(RESET["runtime"], RESET["end_runtime"], code)
    assert not any(x["unknown"] for x in insns)
    require_instructions(insns, {
        0x41BE9A: "c.mv s1, a0", 0x41BEB2: "c.lwsp a5, 4(sp)",
        0x41BEB4: "c.li a1, 2", 0x41BEB6: "c.addi4spn a0, sp, 8",
        0x41BEB8: "sb a5, 9(sp)", 0x41BEBC: "sb s1, 8(sp)",
    })
    if jal_target(find(insns, 0x41BEC0)) != SEND_WRAPPER["runtime"]:
        raise ValueError("reset send target mismatch")
    e = table[RESET["index"]]
    assert e["index_field"] == 31 and e["handler_image_offset"] == "0xeacc"
    return {
        "handler": {
            "index": RESET["index"], "image": f"0x{RESET['image']:x}",
            "runtime": f"0x{RESET['runtime']:08x}", "end_runtime": f"0x{RESET['end_runtime']:08x}",
            "name": e["name"], "handler_ptr": e["handler_ptr"],
        },
        "instructions": insns,
        "lli_slots": lli_slots(insns, code),
        "flag_path": {
            "get_flag_call": "0x41bea0 -> 0x422432, out pointer sp+4",
            "status_branch": find(insns, 0x41BEA8)["text"],
            "status_meaning": "only status==1 reaches the send path; exact in-image return-code meaning not proven",
            "extra_call": "0x41beae -> 0x421fb0(a0=0)",
            "flag_load": find(insns, 0x41BEB2)["text"],
        },
        "buffer": {
            "flag_store": find(insns, 0x41BEB8)["text"],
            "type_store": find(insns, 0x41BEBC)["text"],
            "length": 2,
            "length_instruction": find(insns, 0x41BEB4)["text"],
            "application_bytes_hex": "1f??",
            "type_byte": 31,
            "flag_byte": "unknown/dynamic; stored with sb, so only low 8 bits in application buffer",
        },
        "send_call": {
            "site": "0x41bec0",
            "insn": find(insns, 0x41BEC0)["text"],
            "target": "0x41b900",
            "a1": 2,
            "a0": "sp+8",
        },
        "status": "partial: type and length are static; flag value is dynamic and only its low byte is stored.",
    }


def send_downstream(code: bytes) -> dict:
    # Selected instructions from 0x48d09e; this is a trace slice, not a full CFG.
    insns = dis(0x48D09E, 0x48D15C, code)
    selected = []
    for a in (0x48D0AE, 0x48D0B0, 0x48D0B4, 0x48D0BA,
              0x48D0DE, 0x48D0F0, 0x48D0FC, 0x48D100, 0x48D14E):
        selected.append(find(insns, a))
    return {
        "entry": "0x48d09e",
        "selected_instructions": selected,
        "bounds": "a5=a1-1; a4=0x5db; bgeu accepts 1 <= len <= 0x5dc (inferred from the compare)",
        "calls_in_slice": {
            "0x46295e": "allocation-like call with a0=len",
            "0x4836c6": "object setup-like call with a0=object, a1=len",
            "0x3fb822": "copy-like call with a0=*(object+0x54), a1=len, a2=input, a3=len; exact callee/ABI not proven",
            "0x48dc24": "downstream send/queue-like call",
        },
        "offset_0x54_note": "The copy-like destination is the pointer loaded from *(object+0x54). The field offset establishes neither an inline payload offset nor a prefix length.",
    }


def make_samples(version: dict, wakeup: dict, reset: dict) -> dict:
    lli = []
    for x in version["lli_slots"]:
        lli.append(x)
    c16 = []
    for ins in wakeup["instructions"]:
        if ins.get("kind") == "custom16" and ins.get("mnemonic") in ("c.lbu", "c.sb"):
            c16.append({
                "handler": "wakeup",
                "addr": f"0x{ins['addr']:08x}",
                "bytes": ins["bytes"],
                "text": ins["text"],
                "semantics": ins.get("semantics"),
            })
    return {
        "schema": "okam.hi3861l.response_samples.v1",
        "code_sha256": CODE_SHA256,
        "lli_samples": lli,
        "custom16_samples": c16,
        "payload_samples": [
            {
                "id": "wifi_version_24",
                "handler": "cmd_get_wifi_version",
                "type": 24,
                "length": 4,
                "application_len": 4,
                "application_bytes_hex": version["payload"]["application_bytes_hex"],
                "application_bytes": version["payload"]["application_bytes"],
                "version": version["payload"]["version"],
                "status": "statically constructed at 0x41be10..0x41be2e; len at 0x41be6c",
                "complete_wire_frame": False,
            },
            {
                "id": "wakeup_reason_20",
                "handler": "cmd_get_wakeup_reason",
                "type": 20,
                "length": 2,
                "application_len": 2,
                "application_bytes_hex_prefix": "14",
                "reason": None,
                "status": "type/len static; reason dynamic from 0x421836/0x492f30 table",
                "complete_wire_frame": False,
            },
            {
                "id": "reset_flag_31",
                "handler": "cmd_get_reset_flag",
                "type": 31,
                "length": 2,
                "application_len": 2,
                "application_bytes_hex_prefix": "1f",
                "reset_flag": None,
                "status": "type/len static; flag dynamic from 0x422432 and sp+4; low byte only",
                "complete_wire_frame": False,
            },
        ],
    }


def build_asm(v: dict, w: dict, r: dict, downstream: dict) -> str:
    lines = [
        f"# Hi3861L response handlers (static); code sha256 {CODE_SHA256}",
        f"# load base 0x{BASE:08x}; image->runtime add 0x{BASE:x}",
        "# 48-bit l.li decoded with the commit-pinned Huawei LLI specification.",
        "",
        f"# cmd_get_wifi_version entry 0x{VERSION['runtime']:08x} / image 0x{VERSION['image']:x}",
    ]
    notes = {
        0x41BE10: "sp+8 = incoming a0 (entry index 24)",
        0x41BE1C: "sp+9..10 = 0x0a,0x68",
        0x41BE28: "l.li logging module string",
        0x41BE2E: "sp+11 = 0xa6",
        0x41BE36: "l.li logging module string",
        0x41BE58: "l.li function-name string",
        0x41BE62: "l.li version log format",
        0x41BE6C: "len = 4",
        0x41BE6E: "a0 = sp+8",
        0x41BE70: "call send wrapper 0x41b900",
        0x41BE7A: "a0 = (send return == 0)",
        0x41BE88: "tail to restore helper 0x3fa868",
    }
    for x in v["instructions"]:
        line = f'{x["addr"]:08x}  {x["bytes"]:12s}  {x["text"]}'
        if x["addr"] in notes:
            line += f"    ; {notes[x['addr']]}"
        lines.append(line)
    lines += ["", f"# cmd_get_wakeup_reason entry 0x{WAKEUP['runtime']:08x} / image 0x{WAKEUP['image']:x}"]
    notes_w = {
        0x41BCA0: "get reason code (image 0x14476, runtime 0x421836)",
        0x41BCAE: "l.li reason table base 0x492f30",
        0x41BCB6: "c.lbu reason = table[code-1]",
        0x41BD0C: "sp+8 = index 20",
        0x41BD10: "sp+9 = reason",
        0x41BD14: "call send wrapper; len=2",
    }
    for x in w["instructions"]:
        line = f'{x["addr"]:08x}  {x["bytes"]:12s}  {x["text"]}'
        if x["addr"] in notes_w:
            line += f"    ; {notes_w[x['addr']]}"
        lines.append(line)
    lines += ["", f"# cmd_get_reset_flag entry 0x{RESET['runtime']:08x} / image 0x{RESET['image']:x}"]
    notes_r = {
        0x41BEA0: "get flag into sp+4 (image 0x15072, runtime 0x422432)",
        0x41BEA8: "only status==1 reaches send",
        0x41BEBC: "sp+8 = index 31",
        0x41BEB8: "sp+9 = low byte of flag",
        0x41BEC0: "call send wrapper; len=2",
    }
    for x in r["instructions"]:
        line = f'{x["addr"]:08x}  {x["bytes"]:12s}  {x["text"]}'
        if x["addr"] in notes_r:
            line += f"    ; {notes_r[x['addr']]}"
        lines.append(line)
    lines += ["", f"# send wrapper 0x{SEND_WRAPPER['runtime']:08x} / image 0x{SEND_WRAPPER['image']:x}"]
    for x in v["send_wrapper"]["instructions"]:
        lines.append(f'{x["addr"]:08x}  {x["bytes"]:12s}  {x["text"]}')
    lines += ["", "# downstream payload send slice 0x48d09e; not a complete CFG"]
    for x in downstream["selected_instructions"]:
        lines.append(f'{x["addr"]:08x}  {x["bytes"]:12s}  {x["text"]}')
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--code", default=str(CODE))
    ap.add_argument("--encoder", default=str(ENCODER))
    ap.add_argument("--json", default=str(OUT))
    ap.add_argument("--samples", default=str(SAMPLES))
    ap.add_argument("--asm", default=str(OUT_ASM))
    ap.add_argument("--force-check-failure", action="store_true")
    args = ap.parse_args(argv)

    code = Path(args.code).read_bytes()
    enc = Path(args.encoder).read_bytes()
    identity = verify_identity(code, enc)
    if not all((identity["code_sha256_ok"], identity["encoder_sha256_ok"], identity["image_size_ok"])):
        print(json.dumps(identity, indent=2))
        return 2

    names = disp.host_names(enc)
    table = disp.parse_table(code, names)
    v = version_evidence(code, table)
    w = wakeup_evidence(code, table)
    r = reset_evidence(code, table)
    downstream = send_downstream(code)
    samples = make_samples(v, w, r)

    checks = {
        "code_sha256": identity["code_sha256_ok"],
        "encoder_sha256": identity["encoder_sha256_ok"],
        "version_entry24_handler": table[24]["handler_image_offset"] == "0xea42",
        "wakeup_entry20_handler": table[20]["handler_image_offset"] == "0xe8ce",
        "reset_entry31_handler": table[31]["handler_image_offset"] == "0xeacc",
        "version_type_from_dispatcher": table[24]["index_field"] == 24,
        "wakeup_type_from_dispatcher": table[20]["index_field"] == 20,
        "reset_type_from_dispatcher": table[31]["index_field"] == 31,
        "version_buffer_4_bytes": v["payload"]["application_bytes"] == [24, 10, 104, 166],
        "version_len_4": v["payload"]["length"] == 4,
        "version_send_wrapper": v["send_call"]["target"] == "0x41b900",
        "wakeup_len_2": w["buffer"]["length"] == 2,
        "reset_len_2": r["buffer"]["length"] == 2,
        "wakeup_send_wrapper": w["send_call"]["target"] == "0x41b900",
        "reset_send_wrapper": r["send_call"]["target"] == "0x41b900",
        "version_four_lli_slots": len(v["lli_slots"]) == 4,
        "lli_targets_resolved": all(x["target_string"] for x in v["lli_slots"]),
        "version_no_unknown": not any(x["unknown"] for x in v["instructions"]),
        "wakeup_no_unknown": not any(x["unknown"] for x in w["instructions"]),
        "reset_no_unknown": not any(x["unknown"] for x in r["instructions"]),
        "index38_still_null": table[38]["handler_is_null"],
        "inputs_unchanged": isa.sha256_bytes(code) == CODE_SHA256 and isa.sha256_bytes(enc) == ENCODER_SHA256,
    }
    if args.force_check_failure:
        checks["forced_failure"] = False

    evidence = {
        "schema": "okam.hi3861l.response_evidence.v1",
        "input": identity,
        "isa_source": {
            **isa.ISA_SOURCE,
            "toolchain_status": (
                "No vendor hcc_riscv32 objdump/binary was found locally or in the "
                "OpenHarmony SoC repository.  The decoder implements the "
                "commit-pinned public encodings and validates them against the "
                "target bytes; it is not a vendor objdump."
            ),
            "decoder": {
                "path": str(HERE / "hi3861l_isa.py"),
                "sha256": isa.sha256_file(HERE / "hi3861l_isa.py"),
            },
        },
        "coordinate_system": {
            "load_base": f"0x{BASE:08x}",
            "image_to_runtime": "runtime = 0x40d3c0 + image_offset",
            "no_raw_offset_linearization": True,
        },
        "version": v,
        "wakeup": w,
        "reset": r,
        "downstream_send": downstream,
        "dispatch_type_source": {
            "table_base": f"0x{disp.TABLE_RAM:08x}",
            "flash_alias": f"0x{disp.TABLE_FLASH:08x}",
            "layout": "{u32 index; u32 name_ptr; u32 handler_ptr}",
            "a0_instruction": "0x41ca12 lbu a0,0(s2)",
            "version_index": 24,
            "wakeup_index": 20,
            "reset_index": 31,
            "conclusion": "The type bytes 24/20/31 are observed from the descriptor index field, not inferred from host expectations.",
        },
        "layers": {
            "observed_bytes": [
                "version buffer constants 0x0a,0x68,0xa6 at image 0xea5c..0xea6e",
                "version len=4 at image 0xeaac",
                "lli slots at image 0xea68/0xea76/0xea98/0xeaa2",
                "wakeup/reset length 2 and stack stores",
            ],
            "decoded_semantics": [
                "l.li loads logging strings, not payload values",
                "version buffer = [entry index, 10, 104, 166]",
                "wakeup buffer = [20, reason]",
                "reset buffer = [31, flag_low8]",
            ],
            "inferred_protocol": [
                "host formats type 24 as major.minor.patch",
                "host reads type 20 byte as wakeup reason",
                "host reads type 31 byte as reset flag",
                "the send object has a pointer field at +0x54; no prefix length or wire framing is established",
            ],
            "runtime_observed": [],
        },
        "checks": checks,
        "helper_assumptions": [
            "ROM save/restore co-routines preserve argument and callee-saved registers per their inferred compiler ABI.",
            "Name helpers behave as length/bounded compare; bytewise lookup is a conditional model, not a decoded ROM implementation.",
            "Logging helpers return normally and do not overwrite caller-owned stack buffers.",
        ],
        "limitations": [
            "No live MCU/SDIO/netlink capture; all payloads are statically derived.",
            "No vendor HCC objdump was available; exact behavior is reconstructed from the commit-pinned public encoding plus target bytes.",
            "ROM helpers (0x3fa844 save, 0x3fa868 restore, 0x3fb794 strrchr-like, 0x3fa4ac log, 0x3fb72e/0x3fb74c compare) are outside the code slice; exact symbols are inferred.",
            "The +0x54 field stores a pointer; allocation/headroom and wire framing remain unproven.",
            "Wakeup reason and reset flag values are dynamic; only type/length/placement are proven.",
            "The 4-byte application payload must not be described as a complete wire frame.",
        ],
    }
    Path(args.json).write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    Path(args.samples).write_text(json.dumps(samples, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    Path(args.asm).write_text(build_asm(v, w, r, downstream), encoding="utf-8")

    print(f"code sha256: {identity['code_sha256']}")
    print(f"version type={v['payload']['type_byte']} bytes={v['payload']['application_bytes_hex']} "
          f"len={v['payload']['length']} send={v['send_call']['target']}")
    print(f"wakeup type={w['buffer']['type_byte']} len={w['buffer']['length']} send={w['send_call']['target']}")
    print(f"reset  type={r['buffer']['type_byte']} len={r['buffer']['length']} send={r['send_call']['target']}")
    print(f"lli slots: {[x['addr'] for x in v['lli_slots']]}")
    print(f"checks: {json.dumps(checks, sort_keys=True)}")
    print(f"json: {args.json}")
    print(f"samples: {args.samples}")
    print(f"asm: {args.asm}")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
