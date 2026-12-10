#!/usr/bin/env python3
"""Static producer -> host payload roundtrip model.

The model composes the reviewed MCU header builder (0x48d436) with the host
HCC parser (0x5da4) and the host SDIO block decoder.  It does not execute
target code; the narrow send_arithmetic interpreter substitutes the G getter.
ROM copy/ADMA and transport mapping remain explicit assumptions; the local
mode0 host wrapper constructor is reviewed separately.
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
import hi3861l_send_arithmetic as sa  # noqa: E402
import hi3861l_send_object as so  # noqa: E402
import hi3861l_wrapper_identity as wi
import hi3861l_host_lifetime as lifetime  # noqa: E402
import hi3861l_alias_effects as alias_effects  # noqa: E402
import hi3861l_ownership as ownership  # noqa: E402
import hi3861l_sdio_host_consumer as host  # noqa: E402

CODE = HERE / "analysis/hi3861_code.bin"
KO = HERE / "rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko"
OUT = HERE / "payload_roundtrip_evidence.json"
CODE_SHA = "e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7"
KO_SHA = "49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441"


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def align_up(x: int, n: int = 32) -> int:
    return (x + n - 1) & ~(n - 1)


def align4(x: int) -> int:
    return (x + 3) & ~3


def align512(x: int) -> int:
    return (x + 0x1FF) & ~0x1FF


def insn(code: bytes, addr: int) -> dict:
    return so.get_insn(code, addr)


def mcu_header(code: bytes, length: int, g_pointer: int, g_header: int,
               seq: int, opt0: int, opt4: int, opt8: int,
               previous: tuple[int, int, int, int], preclear: bool) -> dict:
    prev = list(previous)
    if preclear:
        # 0x48d138 andi a4,a4,-0x61 ; 0x48d13c sb a4,1(a5)
        address = 0x1000
        _, mem, pretrace = sa.run_slice(code, 0x48D132, 0x48D13E, {"a5":address}, {address+1:prev[1]})
        prev[1] = mem[address+1]
    r = sa.header(code, length, g=g_header, seq=seq,
                  opt0=opt0, opt4=opt4, opt8=opt8, previous=tuple(prev))
    return {"bytes": bytes(r["bytes"]), "trace": (pretrace if preclear else []) + r["trace"],
            "precleared_previous": tuple(prev)}


def roundtrip(code: bytes, name: str, app: bytes, length: int,
              g_pointer: int = 0x40, g_header: int | None = None,
              seq: int = 0, opt0: int = 1, opt4: int = 0, opt8: int = 0,
              previous: tuple[int, int, int, int] = (0, 0, 0, 0),
              preclear: bool = True, netbuf_len: int | None = None,
              copy_success: bool = True, adma_source_h: bool = True,
              wrapper_header_equals_data: bool = True,
              transport_starts_at_mcu_h: bool = True,
              lifetime_stable: bool | None = None,
              lifetime_assumed: bool = False,
              sg_destination_matches: bool = True,
              sg_length_matches: bool = True,
              transfer_success: bool = True,
              queue_reaches_parser: bool = True,
              ownership_assumed: bool = False,
              w_old_equals_w_new: bool = False,
              skb_shared: bool = False,
              shared_skb_users: int | None = None,
              reference_semantics_assumed: bool = False,
              destructor_target_preserved: bool = True,
              cleanup_to_parser: bool = False,
              parser_type: int = 1,
              parser_mode: int = 0,
              constructor_mode: int = 0,
              wrapper_identity_local: bool = True) -> dict:
    if length < 0 or length != len(app):
        raise ValueError("application byte count must equal nonnegative declared length")
    if g_pointer < 0 or (netbuf_len is not None and netbuf_len < 0):
        raise ValueError("negative pointer offset/netbuf length")
    if g_header is None:
        g_header = g_pointer
    span = align_up(length + g_pointer)
    netbuf_len_test_only = netbuf_len is not None
    if netbuf_len is None:
        netbuf_len = span
    netbuf_len_source = ("test-only override; derived wrapper+4/skb.len span is 0x%x" % span
                         if netbuf_len_test_only else
                         "constructor-local derivation after skb_put(span); kernel skb ABI and preservation until parser remain conditions")
    h = mcu_header(code, length, g_pointer, g_header, seq, opt0, opt4, opt8,
                   previous, preclear)
    hb = h["bytes"]
    host_h = host.hcc_header(hb, netbuf_len)
    host_type = host_h["type"]
    host_header_len = host_h["header_len"]
    host_payload_len = host_h["field12"]
    host_start = host_h["effective_start_offset"]
    host_len = host_payload_len if host_type == 1 else None
    offset = (g_header - opt8 - 4) & 0xFF
    encoded = offset & 0x3F
    header_offset_consistent = (g_pointer == g_header and offset < 64 and
                                4 + encoded + opt8 == g_pointer)
    start_delta = None if host_start is None else host_start - g_pointer
    len_delta = None if host_len is None else host_len - length
    same_start = host_start == g_pointer
    same_len = host_len == length
    field_fits = host_h["field_fits_after_header"]
    sg_total = sum([span])
    sg_padded = align4(sg_total) if sg_total < 0x200 else align512(sg_total)
    sg = {"path": "hcc_transfer a2=0 -> transfer_list read-selector0 -> sglist -> transfer_scatt -> mmc_wait_for_req",
          "destination": "wrapper+0 (skb.data at constructor)",
          "length": "wrapper+4 (skb.len after skb_put(span))",
          "entry_length": span, "entries": 1, "total": sg_total, "padded_total": sg_padded,
          "destination_matches": sg_destination_matches, "length_matches": sg_length_matches,
          "transfer_success": transfer_success, "queue_reaches_parser": queue_reaches_parser}
    if lifetime_stable is True and not lifetime_assumed:
        raise ValueError("lifetime_stable cannot bypass explicit lifetime_assumed")
    if lifetime_stable is None:
        lifetime_stable = lifetime_assumed
    effective_lifetime_assumption = bool(lifetime_assumed and lifetime_stable)
    local_identity = (wrapper_identity_local and lifetime_stable and constructor_mode == 0)
    shared_effect = ownership.consume_effect(shared_skb_users, semantics_assumed=reference_semantics_assumed)
    ownership_separated = (not w_old_equals_w_new and not skb_shared and
                           destructor_target_preserved and not cleanup_to_parser and
                           parser_type == 1 and parser_mode == 0)
    conditional = (copy_success and adma_source_h and wrapper_header_equals_data and transport_starts_at_mcu_h and
                   local_identity and sg_destination_matches and sg_length_matches and
                   transfer_success and queue_reaches_parser and ownership_assumed and ownership_separated and
                   host_type == 1 and same_start and same_len and bool(field_fits))
    if constructor_mode != 0:
        decision = "different-constructor-mode"
    elif not (wrapper_identity_local and lifetime_stable):
        decision = "unknown-wrapper-lifetime"
    elif not wrapper_header_equals_data:
        decision = "unknown-wrapper-identity"
    elif not sg_destination_matches:
        decision = "incompatible-sg-destination"
    elif not sg_length_matches:
        decision = "incompatible-sg-length"
    elif not transfer_success:
        decision = "no-sink-transfer-failure"
    elif not queue_reaches_parser:
        decision = "no-sink-queue"
    elif not ownership_assumed:
        decision = "unknown-ownership"
    elif not destructor_target_preserved:
        decision = "unknown-destructor-target"
    elif w_old_equals_w_new:
        decision = "incompatible-wrapper-eviction"
    elif cleanup_to_parser:
        decision = "incompatible-cleanup-reuse"
    elif skb_shared:
        decision = ("unknown-skb-reference-lifetime" if shared_effect["object_live_after"] is None else
                    "conditional-shared-skb-retained" if shared_effect["object_live_after"] else
                    "incompatible-skb-last-reference")
    elif parser_type != 1 or parser_mode != 0:
        decision = "different-parser-guard"
    elif host_type != 1:
        decision = "different-sink"
    elif not (copy_success and adma_source_h and transport_starts_at_mcu_h):
        decision = "unknown-boundary"
    elif not same_start:
        decision = "incompatible-short-strip" if host_start == 0 else "incompatible-pointer"
    elif not same_len:
        decision = "incompatible-length"
    elif not field_fits:
        decision = "conditional-length-exceeds-netbuf"
    else:
        decision = "conditional-compatible"
        if not header_offset_consistent:
            decision = "conditional-compatible-header-metadata-conflict"
    # Coordinate zero is a byte-stream origin, not equality of MCU/host VAs.
    # Padding is synthetic 0xcc; it must never be presented as firmware output.
    frame = bytearray([0xcc] * max(span, 4, g_pointer+length))
    if copy_success:
        frame[g_pointer:g_pointer+length] = app
    frame[:4] = hb
    known_transfer = (copy_success and adma_source_h and wrapper_header_equals_data and transport_starts_at_mcu_h
                      and local_identity and sg_destination_matches and sg_length_matches
                      and transfer_success and queue_reaches_parser and ownership_assumed and ownership_separated)
    available = host_start is not None and host_len is not None and 0 <= host_start <= host_start+host_len <= len(frame)
    sink_bytes = bytes(frame[host_start:host_start+host_len]) if known_transfer and available and host_type == 1 else None
    synthetic_equal = None if sink_bytes is None else sink_bytes == app
    conditional = conditional and synthetic_equal is True
    return {
        "name": name,
        "app_bytes": app.hex(),
        "length": length,
        "g_pointer": g_pointer,
        "g_header": g_header,
        "seq": seq,
        "options": [opt0, opt4, opt8],
        "previous_header": list(previous),
        "preclear_byte1_bits5_6": preclear,
        "header": hb.hex(),
        "header_bits": {
            "byte0_type": f"(0x{hb[0]:02x}>>4)&7 = {host_type}",
            "byte1_bits5_6": (hb[1] >> 5) & 3,
            "byte1_bit7": (hb[1] >> 7) & 1,
            "byte2_seq_low": hb[2] & 0xF,
            "byte2_len_low": hb[2] >> 4,
            "byte3_len_high": hb[3],
        },
        "mcu": {
            "span_node4": span,
            "header_at_H": True,
            "payload_relative_to_H": g_pointer,
            "payload_length": length,
            "backing_B": "B is not fixed by this model; H=P-G_pointer",
        },
        "host": {
            "netbuf_len": netbuf_len,
            "netbuf_len_source": netbuf_len_source,
            "netbuf_len_test_only": netbuf_len_test_only,
            "type": host_type,
            "header_len": host_header_len,
            "payload_len": host_payload_len,
            "header_stripped": host_h["header_stripped"],
            "effective_start_offset": host_start,
            "sink_length": host_len,
            "field_fits_after_header": field_fits,
            "short_path": bool(host_h["header_stripped"] is False),
        },
        "compare": {
            "start_delta_vs_MCU_P": start_delta,
            "length_delta_vs_MCU_L": len_delta,
            "same_start": same_start,
            "same_length": same_len,
            "application_range_relative_H": [g_pointer, g_pointer + length],
            "sink_range_relative_H": [host_start, host_start + host_len] if host_start is not None and host_len is not None else None,
            "same_bytes": bool(same_start and same_len and conditional),
            "synthetic_same_bytes": synthetic_equal,
            "synthetic_sink_bytes": None if sink_bytes is None else sink_bytes.hex(),
            "synthetic_transport_bytes": frame.hex(),
            "synthetic_backing_size": len(frame),
            "sink_within_synthetic_backing": bool(available),
            "same_bytes_basis": "actual comparison in materialized synthetic byte stream; 0xcc padding is invented; conditional on transfer identity, not runtime or physical pointer equality",
            "header_offset_consistent": header_offset_consistent,
            "encoded_offset": encoded,
            "raw_offset": offset,
        },
        "constructor": {"mode": constructor_mode, "wrapper_header_equals_skb_data": wrapper_header_equals_data},
        "host_lifetime": {"proof_status": "reviewed local contract; alias/callback preservation is still conditional", "local_identity": wrapper_identity_local, "stable": lifetime_stable,
                          "local_direct_scan_only": True, "alias_callee_unknown": True,
                          "preserved_assumption": effective_lifetime_assumption,
                          "sg_destination_matches": sg_destination_matches,
                          "sg_length_matches": sg_length_matches,
                          "transfer_success": transfer_success,
                          "queue_reaches_parser": queue_reaches_parser},
        "sg": sg,
        "ownership": {
            "W_new": {"wrapper": "W_new", "skb": "S_new", "fields": "W0=S_new.data; W4=span; W8=S_new; W14=hcc_adapt_mem_free",
                      "queue": "W_new+0x18/+0x1c at 0x37f0..0x3804; liveness at parser is conditional"},
            "W_old": {"wrapper": "W_old", "skb": "S_old", "source": "handler+0xfc list pop; W_old=node-0x18 at 0x3774",
                      "callback": "0x37d0 load W_old+0x14; 0x37d4 call; delay0x37d8 a0=W_old",
                      "destructor": "callee-local mode0 consume_skb reference release, kfree(W_old); returns to caller which may queue W_new"},
            "W_cleanup": {"source": "0x3a18 transfer-error cleanup; W_cleanup=node-0x18 at 0x3a54",
                           "callback": "0x3aa4 load; 0x3ab0 call; delay0x3ab4 a0=W_cleanup",
                           "destructor": "same local target; real transfer-error path differs from injected cleanup reuse"},
            "separated": bool(ownership_separated),
            "skb_identity_shared": skb_shared,
            "shared_skb_reference_effect": shared_effect if skb_shared else None,
            "shared_retained_is_not_full_compatibility": True,
            "backing_separation": "distinct skb pointers do not establish distinct backing; no destructive backing/metadata aliases remain assumed",
            "assumed": bool(ownership_assumed),
            "destructor_target_preserved": destructor_target_preserved,
            "cleanup_to_parser": cleanup_to_parser,
            "parser_guard": {"type": parser_type, "mode": parser_mode},
            "status": "conditional; W_old/W_new and S_old/S_new separation is an ownership assumption",
        },
        "assumptions": {
            "rom_copy_success": copy_success,
            "adma_source_H": adma_source_h,
            "transport_starts_at_mcu_H_bytes": transport_starts_at_mcu_h,
            "wrapper_fields_preserved_by_alias_callee": effective_lifetime_assumption,
            "sg_effect_and_kernel_abi": True,
            "reference_semantics_assumed": reference_semantics_assumed,
            "queue_branch_model": True,
            "w_old_w_new_separated": bool(ownership_assumed and ownership_separated),
            "destructor_target_preserved": destructor_target_preserved,
            "parser_guard_type1_mode0": parser_type == 1 and parser_mode == 0,
            "post_constructor_alias_and_callback_preservation": lifetime_stable,
        },
        "producer_reachability": (
            ("default headroom value0x40; full-case reachability still needs caller/option proof" if g_pointer == 0x40 and opt0 == 1
             else "candidate setter G=0x24; send path not fully proven" if g_pointer == 0x24
             else "unproven G=0x18; no observed setter caller" if g_pointer == 0x18
             else "arithmetic-only G=0x80; send H>=B/offset truncation not normal" if g_pointer == 0x80
             else "unproven/other")
            + ("; test-only netbuf_len != node+4 span" if netbuf_len != span else "")
            + ("; no-preclear bypass is arithmetic-only, not proven reachable from send" if not preclear else "")
            + ("; arbitrary option values need caller proof" if opt8 or opt0 != 1 or opt4 else "")
        ),
        "decision": decision,
        "conditional_compatible": conditional,
    }


def analyze(code: bytes, ko: bytes, allow_mutated: bool = False) -> dict:
    if sha256(code) != CODE_SHA and not allow_mutated:
        raise ValueError("MCU code SHA mismatch")
    if sha256(ko) != KO_SHA and not allow_mutated:
        raise ValueError("module SHA mismatch")
    header_store_sites = {}
    for addr in (0x48D472, 0x48D47E, 0x48D488, 0x48D496, 0x48D4BC, 0x48D4C4,
                 0x48D138, 0x48D13C, 0x48D4B4, 0x48D4C0):
        i = insn(code, addr)
        header_store_sites[f"0x{addr:08x}"] = {"bytes": i["bytes"], "text": i["text"]}
    def rtc(*args, **kwargs):
        kwargs.setdefault("lifetime_assumed", True)
        kwargs.setdefault("ownership_assumed", True)
        return roundtrip(code, *args, **kwargs)

    cases = {}
    version = bytes.fromhex("180a68a6")
    wake = bytes([0x14, 0x42])
    reset = bytes([0x1f, 0x01])
    cases["L4_version_G40"] = rtc("L4_version_G40", version, 4)
    cases["L2_wakeup_G40"] = rtc("L2_wakeup_G40", wake, 2)
    cases["L2_reset_G40"] = rtc("L2_reset_G40", reset, 2)
    cases["L4_G18"] = rtc("L4_G18", version, 4, g_pointer=0x18)
    cases["L4_G24"] = rtc("L4_G24", version, 4, g_pointer=0x24)
    cases["L4_G80"] = rtc("L4_G80", version, 4, g_pointer=0x80)
    cases["L4_G40_Gheader24"] = rtc("L4_G40_Gheader24", version, 4,
                                   g_pointer=0x40, g_header=0x24)
    cases["L4_G24_Gheader40"] = rtc("L4_G24_Gheader40", version, 4,
                                   g_pointer=0x24, g_header=0x40)
    cases["L4_G40_opt8_1"] = rtc("L4_G40_opt8_1", version, 4, opt8=1)
    cases["L4_G40_previous_high"] = rtc("L4_G40_previous_high", version, 4,
                                       previous=(0, 0x60, 0, 0))
    cases["L4_G40_previous_high_no_preclear"] = rtc(
        "L4_G40_previous_high_no_preclear", version, 4,
        previous=(0, 0x60, 0, 0), preclear=False)
    cases["L4_G40_type0"] = rtc("L4_G40_type0", version, 4, opt0=0)
    cases["L4_G40_short_netbuf"] = rtc("L4_G40_short_netbuf", version, 4,
                                      netbuf_len=0x20)
    cases["L4_G40_field_overrun"] = rtc("L4_G40_field_overrun", (version * 12), 0x30,
                                       netbuf_len=0x60)
    cases["L4_G40_wrapper_unknown"] = rtc("L4_G40_wrapper_unknown", version, 4,
                                         wrapper_header_equals_data=False)
    cases["L4_G40_adma_unknown"] = rtc("L4_G40_adma_unknown", version, 4,
                                      adma_source_h=False)
    cases["L4_G40_copy_unknown"] = rtc("L4_G40_copy_unknown", version, 4,
                                      copy_success=False)
    cases["L4_G40_pointer_changed"] = rtc("L4_G40_pointer_changed", version, 4,
                                         sg_destination_matches=False)
    cases["L4_G40_length_changed"] = rtc("L4_G40_length_changed", version, 4,
                                        sg_length_matches=False)
    cases["L4_G40_transfer_failure"] = rtc("L4_G40_transfer_failure", version, 4,
                                          transfer_success=False)
    cases["L4_G40_queue_branch"] = rtc("L4_G40_queue_branch", version, 4,
                                      queue_reaches_parser=False)
    cases["L4_G40_mode1"] = rtc("L4_G40_mode1", version, 4, constructor_mode=1)
    big = bytes((i * 17) & 0xFF for i in range(0x200))
    cases["L4_G40_sg_padding"] = rtc("L4_G40_sg_padding", big, 0x200)
    cases["L4_G40_lifetime_assumption_off"] = roundtrip(code, "L4_G40_lifetime_assumption_off", version, 4,
                                                         ownership_assumed=True)
    cases["L4_G40_ownership_assumption_off"] = roundtrip(code, "L4_G40_ownership_assumption_off", version, 4,
                                                          lifetime_assumed=True)
    cases["L4_G40_w_old_alias"] = rtc("L4_G40_w_old_alias", version, 4, w_old_equals_w_new=True)
    cases["L4_G40_skb_shared"] = rtc("L4_G40_skb_shared", version, 4, skb_shared=True)
    cases["L4_G40_skb_shared_users1"] = rtc("L4_G40_skb_shared_users1", version, 4, skb_shared=True,
                                            shared_skb_users=1, reference_semantics_assumed=True)
    cases["L4_G40_skb_shared_users2"] = rtc("L4_G40_skb_shared_users2", version, 4, skb_shared=True,
                                            shared_skb_users=2, reference_semantics_assumed=True)
    cases["L4_G40_skb_users2_abi_unknown"] = rtc("L4_G40_skb_users2_abi_unknown", version, 4, skb_shared=True,
                                                shared_skb_users=2)
    cases["L4_G40_destructor_changed"] = rtc("L4_G40_destructor_changed", version, 4,
                                              destructor_target_preserved=False)
    cases["L4_G40_cleanup_parser"] = rtc("L4_G40_cleanup_parser", version, 4, cleanup_to_parser=True)
    cases["L4_G40_parser_guard_type3"] = rtc("L4_G40_parser_guard_type3", version, 4, parser_type=3)

    hobj = host.parse_elf32(ko)
    wrapper_evidence = wi.analyze(ko)
    lifetime_evidence = lifetime.analyze(ko, allow_mutated=allow_mutated)
    alias_evidence = alias_effects.analyze(ko, allow_mutated=True)
    ownership_evidence = ownership.analyze(ko, allow_mutated=True)
    lifetime_valid = all(lifetime_evidence["checks"].values())
    alias_valid = all(alias_evidence["checks"].values())
    ownership_valid = all(ownership_evidence["checks"].values())
    host_contract = host.reviewed_words(hobj, "hcc_adapt_rx_data_process", host.HCC_WORDS)
    host_contract_valid = all(x["matches"] for x in host_contract)
    for case in cases.values():
        case["host_instruction_contract_valid"] = host_contract_valid
        case["host_lifetime_contract_valid"] = lifetime_valid
        case["alias_effects_contract_valid"] = alias_valid
        case["ownership_contract_valid"] = ownership_valid
        if not host_contract_valid:
            case["decision"] = "unknown-host-instruction-contract"
            case["conditional_compatible"] = False
            case["compare"]["same_bytes"] = False
            case["compare"]["synthetic_same_bytes"] = None
        elif not lifetime_valid or not alias_valid:
            case["decision"] = "unknown-host-lifetime"
            case["conditional_compatible"] = False
            case["compare"]["same_bytes"] = False
            case["compare"]["synthetic_same_bytes"] = None
        elif not ownership_valid:
            case["decision"] = "unknown-ownership"
            case["conditional_compatible"] = False
            case["compare"]["same_bytes"] = False
            case["compare"]["synthetic_same_bytes"] = None
    host_sites = {}
    for fn, addrs in {
        "hcc_adapt_rx_data_process": [0x5DBC, 0x5DC0, 0x5E10, 0x5E20, 0x5E30, 0x5E34, 0x5E50, 0x5EF0, 0x5EF8, 0x5EFC, 0x5F00],
        "hcc_transfer_rx_data_handler": [0x3708, 0x370C],
        "oal_sdio_build_rx_list": [0x98A8, 0x98B0, 0x98E0],
        "oal_sdio_transfer_register": [0xADC8, 0xADD0],
        "oal_netbuf_alloc": [0x2C0, 0x2D0],
    }.items():
        f = host.function_slice(hobj, fn)
        ins = {i["addr"]: i for i in host.disassemble(f)}
        for a in addrs:
            i = ins[a]
            off = a - f["module_addr"]
            host_sites[f"0x{a:08x}"] = {"function": fn, "bytes": f["bytes"][off:off + 4].hex(),
                                        "text": i["text"]}

    mcu_sites = {}
    for a in (0x48D10C, 0x48D110, 0x48D12A, 0x48D58E, 0x48D592, 0x48D598):
        i = insn(code, a)
        mcu_sites[f"0x{a:08x}"] = {"bytes": i["bytes"], "text": i["text"],
                                   "target": (isa._branch_target(i) if i.get("mnemonic", "").startswith(("jal", "j", "b")) else None)}

    checks = {
        "code_sha256": sha256(code) == CODE_SHA,
        "module_sha256": sha256(ko) == KO_SHA,
        "wrapper_identity_local": all(wrapper_evidence["checks"].values()),
        "host_lifetime_local": lifetime_valid,
        "alias_effects_summary": alias_valid,
        "ownership_local": ownership_valid,
        "ownership_assumption_off_unknown": cases["L4_G40_ownership_assumption_off"]["decision"] == "unknown-ownership",
        "w_old_alias_incompatible": cases["L4_G40_w_old_alias"]["decision"] == "incompatible-wrapper-eviction",
        "skb_shared_unknown": cases["L4_G40_skb_shared"]["decision"] == "unknown-skb-reference-lifetime",
        "skb_last_reference_incompatible": cases["L4_G40_skb_shared_users1"]["decision"] == "incompatible-skb-last-reference",
        "skb_shared_reference_retained": cases["L4_G40_skb_shared_users2"]["decision"] == "conditional-shared-skb-retained" and not cases["L4_G40_skb_shared_users2"]["conditional_compatible"],
        "skb_reference_abi_required": cases["L4_G40_skb_users2_abi_unknown"]["decision"] == "unknown-skb-reference-lifetime",
        "destructor_changed_unknown": cases["L4_G40_destructor_changed"]["decision"] == "unknown-destructor-target",
        "cleanup_parser_invalid_reuse": cases["L4_G40_cleanup_parser"]["decision"] == "incompatible-cleanup-reuse",
        "parser_guard_type3_different": cases["L4_G40_parser_guard_type3"]["decision"] == "different-parser-guard",
        "lifetime_assumption_off_unknown": cases["L4_G40_lifetime_assumption_off"]["decision"] == "unknown-wrapper-lifetime",
        "host_instruction_contract": host_contract_valid,
        "header_L4_G40": cases["L4_version_G40"]["header"] == "101e4000",
        "header_L2_G40": cases["L2_wakeup_G40"]["header"] == "101e2000",
        "header_G18": cases["L4_G18"]["header"] == "100a4000",
        "header_G24": cases["L4_G24"]["header"] == "10104000",
        "header_preclear_mask": header_store_sites["0x0048d138"]["text"].startswith("andi a4, a4, -0x61"),
        "mcu_load_P": mcu_sites["0x0048d10c"]["text"].startswith("c.lw a5, 0x54(s0)"),
        "mcu_sub_G": mcu_sites["0x0048d110"]["text"].startswith("c.sub a5, a0"),
        "mcu_store_H": mcu_sites["0x0048d12a"]["text"].startswith("c.sw a5, 0x54(s0)"),
        "mcu_adma_span": mcu_sites["0x0048d58e"]["text"].startswith("lw a3, 4(s2)"),
        "mcu_adma_H": mcu_sites["0x0048d592"]["text"].startswith("lw a2, 0(s2)"),
        "mcu_adma_call": mcu_sites["0x0048d598"]["target"] == 0x3F2B5E,
        "header_store_byte0": header_store_sites["0x0048d4bc"]["text"].startswith("c.sb a5, 0(s0)"),
        "header_store_byte1": header_store_sites["0x0048d4c4"]["text"].startswith("c.sb a0, 1(s0)"),
        "header_store_byte2": header_store_sites["0x0048d496"]["text"].startswith("c.sb a5, 2(s0)"),
        "header_store_byte3": header_store_sites["0x0048d488"]["text"].startswith("c.sb a1, 3(s0)"),
        "header_offset_mask": header_store_sites["0x0048d4b4"]["text"].startswith("c.andi a0, 0x1f"),
        "header_high_mask": header_store_sites["0x0048d4c0"]["text"].startswith("c.andi a5, -0x20"),
        "normal_L4_conditional": cases["L4_version_G40"]["decision"] == "conditional-compatible",
        "normal_L2_conditional": cases["L2_wakeup_G40"]["decision"] == "conditional-compatible",
        "normal_L2_reset_conditional": cases["L2_reset_G40"]["decision"] == "conditional-compatible",
        "G18_incompatible": cases["L4_G18"]["decision"].startswith("incompatible"),
        "G24_incompatible": cases["L4_G24"]["decision"].startswith("incompatible"),
        "G80_incompatible": cases["L4_G80"]["decision"].startswith("incompatible"),
        "two_getters_40_24_metadata_conflict": cases["L4_G40_Gheader24"]["decision"] == "conditional-compatible-header-metadata-conflict",
        "two_getters_24_40_incompatible": cases["L4_G24_Gheader40"]["decision"].startswith("incompatible"),
        "opt8_1_compatible": cases["L4_G40_opt8_1"]["decision"] == "conditional-compatible",
        "previous_high_precleared": cases["L4_G40_previous_high"]["decision"] == "conditional-compatible",
        "previous_high_no_preclear_incompatible": cases["L4_G40_previous_high_no_preclear"]["decision"].startswith("incompatible"),
        "type0_different_sink": cases["L4_G40_type0"]["decision"] == "different-sink",
        "short_netbuf_incompatible": cases["L4_G40_short_netbuf"]["decision"].startswith("incompatible"),
        "field_overrun_conditional": cases["L4_G40_field_overrun"]["decision"] == "conditional-length-exceeds-netbuf",
        "wrapper_identity_unknown": cases["L4_G40_wrapper_unknown"]["decision"] == "unknown-wrapper-identity",
        "pointer_changed_sg": cases["L4_G40_pointer_changed"]["decision"] == "incompatible-sg-destination",
        "length_changed_sg": cases["L4_G40_length_changed"]["decision"] == "incompatible-sg-length",
        "transfer_failure_no_sink": cases["L4_G40_transfer_failure"]["decision"] == "no-sink-transfer-failure",
        "queue_branch_no_sink": cases["L4_G40_queue_branch"]["decision"] == "no-sink-queue",
        "mode1_different": cases["L4_G40_mode1"]["decision"] == "different-constructor-mode",
        "normal_netbuf_derived": not cases["L4_version_G40"]["host"]["netbuf_len_test_only"] and cases["L4_version_G40"]["host"]["netbuf_len"] == 0x60,
        "normal_sg_path": cases["L4_version_G40"]["sg"]["destination_matches"] and cases["L4_version_G40"]["sg"]["length_matches"] and cases["L4_version_G40"]["sg"]["transfer_success"] and cases["L4_version_G40"]["sg"]["queue_reaches_parser"],
        "sg_padding_case": cases["L4_G40_sg_padding"]["sg"]["total"] == 0x240 and cases["L4_G40_sg_padding"]["sg"]["padded_total"] == 0x400,
        "adma_boundary_unknown": cases["L4_G40_adma_unknown"]["decision"] == "unknown-boundary",
        "copy_boundary_unknown": cases["L4_G40_copy_unknown"]["decision"] == "unknown-boundary",
        "host_header_read": host_sites["0x00005dbc"]["text"].startswith("lw $2, 0($4)"),
        "host_header_byte": host_sites["0x00005dc0"]["text"].startswith("lbu $3, 0($2)"),
        "host_netbuf": host_sites["0x00005e10"]["text"].startswith("lw $17, 8($16)"),
        "host_len": host_sites["0x00005e20"]["text"].startswith("lw $4, 80($17)"),
        "host_data": host_sites["0x00005ef0"]["text"].startswith("lw $5, 164($17)"),
        "host_transfer_header": host_sites["0x00003708"]["text"].startswith("lw $30, 0($16)"),
        "host_transfer_byte": host_sites["0x0000370c"]["text"].startswith("lbu $2, 0($30)"),
        "host_alloc_callback": host_sites["0x000098a8"]["text"].startswith("lw $2, 12($18)"),
        "host_alloc_jalr": host_sites["0x000098b0"]["text"].startswith("jalr $2"),
        "host_list_node": host_sites["0x000098e0"]["text"].startswith("sw $30, 24($17)"),
        "host_register_ops": host_sites["0x0000add0"]["text"].startswith("sw $5, 12($4)"),
        "host_netbuf_data_store": host_sites["0x000002d0"]["text"].startswith("sw $3, 164($2)"),
        "host_short_compare": host_sites["0x00005e30"]["text"] == "sltu",
        "host_short_branch": host_sites["0x00005e34"]["text"].startswith("beq $5, $0"),
        "host_field_store": host_sites["0x00005e50"]["text"].startswith("sw $5, 80($17)"),
        "host_advance_addu": host_sites["0x00005ef8"]["text"] == "addu",
        "host_len_store": host_sites["0x00005efc"]["text"].startswith("sw $4, 80($17)"),
        "host_ptr_store": host_sites["0x00005f00"]["text"].startswith("sw $3, 164($17)"),
    }
    return {
        "schema": "okam.hi3861l.payload_roundtrip_evidence.v7",
        "inputs": {"mcu_code": {"path": str(CODE), "sha256": sha256(code), "size": len(code)},
                   "module": {"path": str(KO), "sha256": sha256(ko), "size": len(ko)}},
        "coordinates": {"mcu_base": "0x40d3c0", "header_builder": "0x48d436..0x48d4c8",
                        "host_parser": "0x5da4", "host_header_reader": "0x5e1c..0x5f00"},
        "header_store_sites": header_store_sites,
        "wrapper_identity": wrapper_evidence,
        "host_lifetime": lifetime_evidence,
        "alias_effects": alias_evidence,
        "ownership": ownership_evidence,
        "host_instruction_contract": host_contract,
        "mcu_pointer_sites": mcu_sites,
        "host_pointer_sites": host_sites,
        "pointer_chain": {
            "mcu": {
                "P": "0x48d10c lw a5,0x54(s0)",
                "H": "0x48d110 sub a5,a0; 0x48d12a sw a5,0x54(s0); node+0=H",
                "span": "node+4=align_up(L+G_pointer,32)",
                "ADMA": "0x48d5b2 serializer walks 0xebd00; 0x48d560 submit; 0x48d58e lw a3,4(s2) span; 0x48d592 lw a2,0(s2) H; 0x48d598 ->0x3f2b5e candidate",
            },
            "host": {
                "wrapper": "hcc_adapt_rx_data_process arg a0",
                "header_pointer": "0($wrapper), read at 0x5dbc and 0x3708",
                "netbuf": "8($wrapper), read at 0x5e10",
                "netbuf_len": "0x50($netbuf), read at 0x5e20",
                "netbuf_data": "0xa4($netbuf), read at 0x5ef0",
            },
            "missing": "transport byte correspondence from MCU H to host stream origin, target ROM copy/ADMA implementation and runtime invariants",
            "wrapper_source": "local g_bus_ops -> hcc_alloc_unc_buf -> g_hcc_bus_opt+0x18 -> hcc_adapt_alloc_unc_buf -> hcc_structure_conversion mode0",
            "assumption": "local mode0 constructor proves wrapper+0 == skb.data at construction; transport byte origin corresponds to MCU H, never numeric host VA == MCU VA",
        },
        "cases": cases,
        "compatibility_matrix": [
            {"case": k, "decision": v["decision"], "header": v["header"],
             "g_pointer": v["g_pointer"], "host_start": v["host"]["effective_start_offset"],
             "host_len": v["host"]["sink_length"],
             "start_delta": v["compare"]["start_delta_vs_MCU_P"],
             "length_delta": v["compare"]["length_delta_vs_MCU_L"],
             "producer": v["producer_reachability"]}
            for k, v in cases.items()
        ],
        "checks": checks,
        "limitations": [
            "No runtime/wire; this is a static relative-address model.",
            "Target ROM copy/ADMA and actual transport delivery remain assumptions; host mode0 wrapper writer is local and reviewed.",
            "wrapper+0=skb.data at local mode0 construction; init success, unchanged tables and pointer invariants before parser are conditions.",
            "MCU H and host data pointer belong to different address spaces; only byte-stream origins are compared.",
            "Exceeding netbuf length does not by itself establish physical out-of-bounds access or an exploitable vulnerability.",
            "HCC type1 user sink boundary is host-static; type0/other sinks are not covered by the same claim.",
            "Raw offset truncation and G=0x80 are arithmetic examples, not full send-path reachability.",
        ],
    }


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--code", default=str(CODE))
    ap.add_argument("--ko", default=str(KO))
    ap.add_argument("--out", "--json", dest="out", default=str(OUT))
    ap.add_argument("--force-check-failure", action="store_true")
    args = ap.parse_args(argv)
    ev = analyze(Path(args.code).read_bytes(), Path(args.ko).read_bytes())
    if args.force_check_failure:
        ev["checks"]["forced_failure"] = False
    Path(args.out).write_text(json.dumps(ev, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"header L4: {ev['cases']['L4_version_G40']['header']}")
    print(f"decisions: {json.dumps({k:v['decision'] for k,v in ev['cases'].items()}, sort_keys=True)}")
    print(f"checks: {json.dumps(ev['checks'], sort_keys=True)}")
    print(f"json: {args.out}")
    return 0 if all(ev["checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
