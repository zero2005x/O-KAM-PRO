"""Tests for the MCU header -> host type1 payload roundtrip model."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

FW = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FW))
import hi3861l_payload_roundtrip as rt  # noqa: E402
import hi3861l_sdio_host_consumer as host  # noqa: E402


class RoundtripTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = rt.CODE.read_bytes()
        cls.ko = rt.KO.read_bytes()
        cls.ev = rt.analyze(cls.code, cls.ko)
        cls.c = cls.ev["cases"]

    def test_headers(self):
        self.assertEqual(self.c["L4_version_G40"]["header"], "101e4000")
        self.assertEqual(self.c["L2_wakeup_G40"]["header"], "101e2000")
        self.assertEqual(self.c["L2_reset_G40"]["header"], "101e2000")
        self.assertEqual(self.c["L4_G18"]["header"], "100a4000")
        self.assertEqual(self.c["L4_G24"]["header"], "10104000")
        self.assertEqual(self.c["L4_G80"]["header"], "101e4000")

    def test_header_store_sites(self):
        s = self.ev["header_store_sites"]
        self.assertTrue(s["0x0048d4bc"]["text"].startswith("c.sb a5, 0(s0)"))
        self.assertTrue(s["0x0048d4c4"]["text"].startswith("c.sb a0, 1(s0)"))
        self.assertTrue(s["0x0048d496"]["text"].startswith("c.sb a5, 2(s0)"))
        self.assertTrue(s["0x0048d488"]["text"].startswith("c.sb a1, 3(s0)"))
        self.assertTrue(s["0x0048d138"]["text"].startswith("andi a4, a4, -0x61"))

    def test_normal_version(self):
        c = self.c["L4_version_G40"]
        self.assertEqual(c["decision"], "conditional-compatible")
        self.assertEqual(c["host"]["type"], 1)
        self.assertEqual(c["host"]["header_len"], 0x40)
        self.assertEqual(c["host"]["payload_len"], 4)
        self.assertEqual(c["compare"]["start_delta_vs_MCU_P"], 0)
        self.assertEqual(c["compare"]["length_delta_vs_MCU_L"], 0)
        self.assertTrue(c["compare"]["same_bytes"])
        self.assertTrue(c["compare"]["header_offset_consistent"])

    def test_normal_wakeup_reset(self):
        for k in ("L2_wakeup_G40", "L2_reset_G40"):
            c = self.c[k]
            self.assertEqual(c["decision"], "conditional-compatible", k)
            self.assertEqual(c["host"]["sink_length"], 2, k)
            self.assertEqual(c["compare"]["start_delta_vs_MCU_P"], 0, k)
            self.assertTrue(c["compare"]["same_bytes"], k)

    def test_g18_short_strip(self):
        c = self.c["L4_G18"]
        self.assertEqual(c["decision"], "incompatible-short-strip")
        self.assertEqual(c["host"]["effective_start_offset"], 0)
        self.assertEqual(c["compare"]["start_delta_vs_MCU_P"], -0x18)
        self.assertFalse(c["compare"]["same_bytes"])

    def test_g24_pointer_mismatch(self):
        c = self.c["L4_G24"]
        self.assertEqual(c["decision"], "incompatible-pointer")
        self.assertEqual(c["host"]["effective_start_offset"], 0x40)
        self.assertEqual(c["compare"]["start_delta_vs_MCU_P"], 0x1C)
        self.assertEqual(c["compare"]["length_delta_vs_MCU_L"], 0)

    def test_g80_pointer_mismatch(self):
        c = self.c["L4_G80"]
        self.assertEqual(c["decision"], "incompatible-pointer")
        self.assertEqual(c["host"]["effective_start_offset"], 0x40)
        self.assertEqual(c["compare"]["start_delta_vs_MCU_P"], -0x40)
        self.assertFalse(c["compare"]["header_offset_consistent"])

    def test_two_getters_40_24_metadata_conflict(self):
        c = self.c["L4_G40_Gheader24"]
        self.assertEqual(c["decision"], "conditional-compatible-header-metadata-conflict")
        self.assertEqual(c["compare"]["start_delta_vs_MCU_P"], 0)
        self.assertFalse(c["compare"]["header_offset_consistent"])

    def test_two_getters_24_40_mismatch(self):
        c = self.c["L4_G24_Gheader40"]
        self.assertEqual(c["decision"], "incompatible-pointer")
        self.assertEqual(c["compare"]["start_delta_vs_MCU_P"], 0x1C)

    def test_options8_compatible(self):
        c = self.c["L4_G40_opt8_1"]
        self.assertEqual(c["decision"], "conditional-compatible")
        self.assertEqual(c["header"], "901d4000")
        self.assertTrue(c["compare"]["header_offset_consistent"])

    def test_preclear_high_bits(self):
        self.assertEqual(self.c["L4_G40_previous_high"]["decision"], "conditional-compatible")
        c = self.c["L4_G40_previous_high_no_preclear"]
        self.assertEqual(c["decision"], "incompatible-pointer")
        self.assertEqual(c["host"]["header_len"], 0x43)

    def test_type0_different_sink(self):
        c = self.c["L4_G40_type0"]
        self.assertEqual(c["decision"], "different-sink")
        self.assertEqual(c["host"]["type"], 0)
        self.assertIsNone(c["host"]["sink_length"])

    def test_short_netbuf(self):
        c = self.c["L4_G40_short_netbuf"]
        self.assertEqual(c["decision"], "incompatible-short-strip")
        self.assertEqual(c["host"]["effective_start_offset"], 0)
        self.assertEqual(c["compare"]["start_delta_vs_MCU_P"], -0x40)

    def test_field_overrun(self):
        c = self.c["L4_G40_field_overrun"]
        self.assertEqual(c["decision"], "conditional-length-exceeds-netbuf")
        self.assertFalse(c["host"]["field_fits_after_header"])
        self.assertEqual(c["host"]["sink_length"], 0x30)

    def test_wrapper_boundary_unknown(self):
        c = self.c["L4_G40_wrapper_unknown"]
        self.assertEqual(c["decision"], "unknown-wrapper-identity")
        self.assertFalse(c["conditional_compatible"])

    def test_adma_boundary_unknown(self):
        c = self.c["L4_G40_adma_unknown"]
        self.assertEqual(c["decision"], "unknown-boundary")

    def test_copy_boundary_unknown(self):
        c = self.c["L4_G40_copy_unknown"]
        self.assertEqual(c["decision"], "unknown-boundary")

    def test_pointer_sites(self):
        s = self.ev["host_pointer_sites"]
        self.assertEqual(s["0x00005dbc"]["text"], "lw $2, 0($4)")
        self.assertEqual(s["0x00005e10"]["text"], "lw $17, 8($16)")
        self.assertEqual(s["0x00005e20"]["text"], "lw $4, 80($17)")
        self.assertEqual(s["0x00005ef0"]["text"], "lw $5, 164($17)")
        self.assertEqual(s["0x00003708"]["text"], "lw $30, 0($16)")
        self.assertEqual(s["0x000098b0"]["text"], "jalr $2")

    def test_host_advance_mutation_is_semantic(self):
        ko = bytearray(self.ko)
        o = host.parse_elf32(bytes(ko))
        f = host.function_slice(o, "hcc_adapt_rx_data_process")
        off = f["file_offset"] + (0x5EF8 - f["module_addr"])
        self.assertEqual(ko[off:off + 4].hex(), "2118a300")
        ko[off:off + 4] = (0x00A31823).to_bytes(4, "little")  # addu -> subu
        ev = rt.analyze(self.code, bytes(ko), allow_mutated=True)
        self.assertFalse(ev["checks"]["host_advance_addu"])
        self.assertTrue(ev["checks"]["host_ptr_store"])

    def test_header_model_follows_instruction_bytes(self):
        # Mutate the 4-byte andi a5,a0,1 at 0x48d4a8 to an andi 2; with an odd
        # raw offset (options[8]=1) the header bit7 changes.  This is a
        # semantic input, not an SHA-only rejection.
        b = bytearray(self.code)
        off = 0x48D4A8 - 0x40D3C0
        self.assertEqual(b[off:off + 4].hex(), "93771500")
        b[off:off + 4] = bytes.fromhex("93772500")  # andi a5,a0,2
        c = rt.roundtrip(bytes(b), "mut", bytes.fromhex("180a68a6"), 4, opt8=1)
        self.assertNotEqual(c["header"], "901d4000")
        self.assertEqual(c["header"][:2], "10")


    def test_normal_sg_and_netbuf_derived(self):
        c = self.c["L4_version_G40"]
        self.assertFalse(c["host"]["netbuf_len_test_only"])
        self.assertEqual(c["host"]["netbuf_len"], 0x60)
        self.assertEqual(c["sg"]["destination"], "wrapper+0 (skb.data at constructor)")
        self.assertEqual(c["sg"]["length"], "wrapper+4 (skb.len after skb_put(span))")
        self.assertEqual(c["sg"]["total"], 0x60)
        self.assertEqual(c["sg"]["padded_total"], 0x60)
        self.assertTrue(c["sg"]["destination_matches"])
        self.assertTrue(c["sg"]["length_matches"])
        self.assertTrue(c["sg"]["transfer_success"])

    def test_pointer_changed_sg(self):
        c = self.c["L4_G40_pointer_changed"]
        self.assertEqual(c["decision"], "incompatible-sg-destination")
        self.assertFalse(c["host_lifetime"]["sg_destination_matches"])
        self.assertIsNone(c["compare"]["synthetic_sink_bytes"])

    def test_length_changed_sg(self):
        c = self.c["L4_G40_length_changed"]
        self.assertEqual(c["decision"], "incompatible-sg-length")
        self.assertFalse(c["host_lifetime"]["sg_length_matches"])

    def test_transfer_failure_no_sink(self):
        c = self.c["L4_G40_transfer_failure"]
        self.assertEqual(c["decision"], "no-sink-transfer-failure")
        self.assertFalse(c["sg"]["transfer_success"])
        self.assertIsNone(c["compare"]["synthetic_sink_bytes"])

    def test_queue_branch_no_sink(self):
        c = self.c["L4_G40_queue_branch"]
        self.assertEqual(c["decision"], "no-sink-queue")
        self.assertFalse(c["sg"]["queue_reaches_parser"])

    def test_mode1_different_constructor(self):
        c = self.c["L4_G40_mode1"]
        self.assertEqual(c["decision"], "different-constructor-mode")
        self.assertEqual(c["constructor"]["mode"], 1)

    def test_lifetime_helper_contract(self):
        life = self.ev["host_lifetime"]
        self.assertTrue(life["checks"]["no_post_constructor_payload_field_stores"])
        self.assertTrue(life["checks"]["sg_destination_is_wrapper0"])
        self.assertTrue(life["checks"]["sg_length_is_wrapper4"])
        self.assertTrue(life["checks"]["hcc_transfer_count0"])
        self.assertTrue(life["checks"]["failure_branch"])
        self.assertEqual(life["post_constructor_payload_field_stores"], [])

    def test_lifetime_pointer_store_mutation(self):
        b = bytearray(self.ko)
        off = 0x60 + 0x6314
        self.assertEqual(b[off:off+4].hex(), "000002ae")
        b[off:off+4] = bytes.fromhex("040002ae")  # sw v0,4(s0), not wrapper+0
        ev = rt.lifetime.analyze(bytes(b), allow_mutated=True)
        self.assertFalse(ev["checks"]["constructor_mode0"])
        self.assertFalse(ev["checks"]["constructor_header_equals_skb_data"])

    def test_lifetime_data_callback_mutation(self):
        obj = host.parse_elf32(self.ko)
        sec = next(x for x in obj["sections"] if x["name"] == ".data")
        b = bytearray(self.ko)
        off = sec["file_offset"] + 0x118
        old = int.from_bytes(b[off:off+4], "little")
        self.assertEqual(old, 0x1CFC)
        b[off:off+4] = (old + 1).to_bytes(4, "little")
        ev = rt.lifetime.analyze(bytes(b), allow_mutated=True)
        self.assertFalse(ev["checks"]["wrapper_identity_local"])

    def test_lifetime_sg_destination_mutation(self):
        b = bytearray(self.ko)
        off = 0x60 + 0x94F0
        self.assertEqual(b[off:off+4].hex(), "e8ff488c")
        b[off:off+4] = bytes.fromhex("ecff488c")  # -24 -> -20
        ev = rt.lifetime.analyze(bytes(b), allow_mutated=True)
        self.assertFalse(ev["checks"]["sg_destination_is_wrapper0"])

    def test_lifetime_sg_length_mutation(self):
        b = bytearray(self.ko)
        off = 0x60 + 0x9500
        self.assertEqual(b[off:off+4].hex(), "ecff498c")
        b[off:off+4] = bytes.fromhex("e8ff498c")  # -20 -> -24
        ev = rt.lifetime.analyze(bytes(b), allow_mutated=True)
        self.assertFalse(ev["checks"]["sg_length_is_wrapper4"])

    def test_lifetime_count_branch_mutation(self):
        b = bytearray(self.ko)
        off = 0x60 + 0x3640
        self.assertEqual(b[off:off+4].hex(), "21300000")
        b[off:off+4] = bytes.fromhex("01000624")  # addiu $6,$0,1
        ev = rt.lifetime.analyze(bytes(b), allow_mutated=True)
        self.assertFalse(ev["checks"]["hcc_transfer_count0"])

    def test_lifetime_failure_branch_mutation(self):
        b = bytearray(self.ko)
        off = 0x60 + 0x3644
        self.assertEqual(b[off:off+4].hex(), "f4004014")
        b[off:off+4] = bytes(4)  # bne -> nop
        ev = rt.lifetime.analyze(bytes(b), allow_mutated=True)
        self.assertFalse(ev["checks"]["failure_branch"])

    def test_lifetime_queue_field_store_mutation(self):
        b = bytearray(self.ko)
        off = 0x60 + 0x3800
        self.assertEqual(b[off:off+4].hex(), "180004ae")
        b[off:off+4] = bytes.fromhex("000004ae")  # queue list store +0x18 -> +0
        ev = rt.lifetime.analyze(bytes(b), allow_mutated=True)
        self.assertFalse(ev["checks"]["no_post_constructor_payload_field_stores"])


    def test_sg_padding_case(self):
        c = self.c["L4_G40_sg_padding"]
        self.assertEqual(c["sg"]["total"], 0x240)
        self.assertEqual(c["sg"]["padded_total"], 0x400)
        self.assertEqual(c["host"]["sink_length"], 0x200)
        self.assertEqual(c["decision"], "conditional-compatible")


    def test_alias_effects_summary(self):
        a = self.ev["alias_effects"]
        self.assertTrue(all(a["checks"].values()))
        self.assertIn("conditional", a["lifetime_status"])
        self.assertEqual(len(a["callback_edges"]), 4)
        self.assertEqual(a["callback_binding"]["resolved_names"], ["hcc_adapt_mem_free"])
        self.assertEqual(a["direct_store_scan"]["status"], "local-direct-scan-only")

    def test_lifetime_assumption_is_explicit(self):
        c = self.c["L4_version_G40"]
        self.assertTrue(c["host_lifetime"]["preserved_assumption"])
        self.assertTrue(c["assumptions"]["wrapper_fields_preserved_by_alias_callee"])
        self.assertTrue(c["host_lifetime"]["alias_callee_unknown"])
        off = self.c["L4_G40_lifetime_assumption_off"]
        self.assertEqual(off["decision"], "unknown-wrapper-lifetime")
        self.assertFalse(off["host_lifetime"]["preserved_assumption"])

    def test_alias_copy_then_store_counterexample(self):
        s = rt.alias_effects.AliasState()
        before = dict(s.w)
        s.copy_alias_store(0xDEAD)
        self.assertNotEqual(s.w[0], before[0])
        self.assertEqual(s.w[4], before[4])

    def test_alias_byte_half_partial_write_counterexample(self):
        s = rt.alias_effects.AliasState()
        before = dict(s.w)
        s.byte_half_store(0, 0x11223344)
        self.assertNotEqual(s.w[0], before[0])
        self.assertEqual(s.w[4], before[4])

    def test_alias_stack_reload_counterexample(self):
        s = rt.alias_effects.AliasState()
        s.stack_reload_alias(0xFEED)
        self.assertEqual(s.w[0], 0xFEED)

    def test_alias_unknown_callback_counterexample(self):
        s = rt.alias_effects.AliasState()
        s.unknown_call_write()
        self.assertTrue(s.unknown)
        self.assertIsNone(s.w[0])

    def test_alias_unrelated_store_is_not_false_positive(self):
        s = rt.alias_effects.AliasState()
        before = dict(s.w)
        s.legal_unrelated_store()
        self.assertEqual(s.w, before)
        self.assertEqual(s.s[0x50], 0x20)

    def test_alias_unknown_edge_sites(self):
        a = self.ev["alias_effects"]
        sites = {e["site"] for e in a["unknown_edges"]}
        self.assertIn("0x5ddc", sites)
        self.assertIn("0x5ec8", sites)
        self.assertIn("0x3ab0", sites)
        self.assertIn("0x37d4", sites)


    def test_alias_helper_contract(self):
        a = self.ev["alias_effects"]
        self.assertTrue(a["checks"]["unknown_callback_edge_words"])
        self.assertTrue(a["checks"]["direct_store_scan"])
        self.assertEqual(a["lifetime_status"].split(";")[0], "conditional")

    def test_alias_unknown_edge_word_mutation(self):
        b = bytearray(self.ko)
        off = 0x60 + 0x5DD8
        self.assertEqual(b[off:off+4].hex(), "1400828c")
        b[off:off+4] = bytes.fromhex("1400028e")
        ev = rt.alias_effects.analyze(bytes(b), allow_mutated=True)
        self.assertFalse(ev["checks"]["unknown_callback_edge_words"])


    def test_ownership_helper_contract(self):
        o = self.ev["ownership"]
        self.assertTrue(all(o["checks"].values()))
        self.assertFalse(o["unconditional"])
        self.assertEqual(o["W_old"] if "W_old" in o else o["objects"]["W_old"]["receiver"], "W_old = node-0x18; delay a0=W_old")

    def test_ownership_chains_are_distinct(self):
        o = self.ev["ownership"]["objects"]
        self.assertEqual(o["W_new"]["assignment"]["simm"], -0x18)
        self.assertEqual(o["W_new"]["queue_node"]["simm"], 0x18)
        self.assertEqual(o["W_old"]["node_to_wrapper"]["simm"], -0x18)
        self.assertEqual(o["W_old"]["callback_arg_delay"]["rs"], 30)
        self.assertNotEqual(o["W_new"]["assignment"]["section_offset"], o["W_old"]["node_to_wrapper"]["section_offset"])

    def test_destructor_mode0_and_mode1(self):
        d = self.ev["ownership"]["destructor"]
        self.assertEqual(d["mode0"]["skb_load"]["simm"], 8)
        self.assertEqual(d["mode0"]["consume_skb"]["text"], "jalr $2")
        self.assertIn("caller continuation", d["mode0"]["scope"])
        self.assertIn("0x57f0", d["mode1"]["kfree_w0"])
        self.assertEqual(d["mode1"]["data_load"]["rs"], 4)
        self.assertEqual(d["mode1"]["kfree_data_call"]["rs"], 25)

    def test_ownership_assumption_is_explicit(self):
        c = self.c["L4_version_G40"]
        self.assertTrue(c["ownership"]["assumed"])
        self.assertTrue(c["ownership"]["separated"])
        self.assertTrue(c["assumptions"]["w_old_w_new_separated"])
        off = self.c["L4_G40_ownership_assumption_off"]
        self.assertEqual(off["decision"], "unknown-ownership")
        self.assertFalse(off["ownership"]["assumed"])

    def test_w_old_alias_counterexample(self):
        c = self.c["L4_G40_w_old_alias"]
        self.assertEqual(c["decision"], "incompatible-wrapper-eviction")
        self.assertFalse(c["ownership"]["separated"])

    def test_shared_skb_counterexample(self):
        c = self.c["L4_G40_skb_shared"]
        self.assertEqual(c["decision"], "unknown-skb-reference-lifetime")
        self.assertIsNone(c["ownership"]["shared_skb_reference_effect"]["object_live_after"])
        self.assertFalse(c["ownership"]["separated"])

    def test_destructor_target_changed(self):
        c = self.c["L4_G40_destructor_changed"]
        self.assertEqual(c["decision"], "unknown-destructor-target")
        self.assertFalse(c["ownership"]["destructor_target_preserved"])

    def test_cleanup_to_parser_is_invalid_reuse(self):
        c = self.c["L4_G40_cleanup_parser"]
        self.assertEqual(c["decision"], "incompatible-cleanup-reuse")
        self.assertIsNone(c["compare"]["synthetic_sink_bytes"])

    def test_parser_guard_type3_different(self):
        c = self.c["L4_G40_parser_guard_type3"]
        self.assertEqual(c["decision"], "different-parser-guard")
        self.assertEqual(c["ownership"]["parser_guard"]["type"], 3)

    def test_owned_state_normal_separation(self):
        s = rt.ownership.OwnedState(kernel_free_semantics_assumed=True)
        s.evict()
        self.assertTrue(s.parser_receives())
        self.assertNotIn(s.W_new["S"], s.freed)
        self.assertIn(s.W_old["S"], s.freed)

    def test_owned_state_w_old_alias_frees_new(self):
        s = rt.ownership.OwnedState(kernel_free_semantics_assumed=True)
        s.make_alias()
        s.evict()
        self.assertFalse(s.parser_receives())

    def test_owned_state_shared_skb_unknown_references(self):
        s = rt.ownership.OwnedState(kernel_free_semantics_assumed=True)
        s.share_skb()
        s.evict()
        self.assertIsNone(s.parser_receives())
        self.assertNotIn(s.W_new["S"], s.freed)

    def test_owned_state_cleanup_not_parser(self):
        s = rt.ownership.OwnedState(kernel_free_semantics_assumed=True)
        s.cleanup_to_parser()
        self.assertFalse(s.parser_receives())

    def test_shared_skb_last_reference_release(self):
        c = self.c["L4_G40_skb_shared_users1"]
        self.assertEqual(c["decision"], "incompatible-skb-last-reference")
        self.assertFalse(c["ownership"]["shared_skb_reference_effect"]["object_live_after"])
        s = rt.ownership.OwnedState(kernel_free_semantics_assumed=True)
        s.share_skb(users=1); s.evict()
        self.assertFalse(s.parser_receives())
        self.assertEqual(s.users[s.W_new["S"]], 0)

    def test_shared_skb_retained_reference_does_not_invalidate(self):
        c = self.c["L4_G40_skb_shared_users2"]
        self.assertEqual(c["decision"], "conditional-shared-skb-retained")
        self.assertTrue(c["ownership"]["shared_skb_reference_effect"]["object_live_after"])
        s = rt.ownership.OwnedState(kernel_free_semantics_assumed=True)
        s.share_skb(users=2); s.evict()
        self.assertTrue(s.parser_receives())
        self.assertEqual(s.users[s.W_new["S"]], 1)
        self.assertNotIn(s.W_new["S"], s.freed)
        self.assertFalse(s.W_old["live"])

    def test_retained_reference_does_not_prove_payload_compatibility(self):
        c = self.c["L4_G40_skb_shared_users2"]
        self.assertFalse(c["conditional_compatible"])
        self.assertFalse(c["compare"]["same_bytes"])
        self.assertIsNone(c["compare"]["synthetic_same_bytes"])
        self.assertFalse(c["ownership"]["separated"])

    def test_reference_count_requires_abi_assumption(self):
        c = self.c["L4_G40_skb_users2_abi_unknown"]
        self.assertEqual(c["decision"], "unknown-skb-reference-lifetime")
        self.assertIsNone(c["ownership"]["shared_skb_reference_effect"]["users_after"])
        s = rt.ownership.OwnedState()
        s.evict()
        self.assertIsNone(s.W_old["live"])
        self.assertIsNone(s.events[0]["consume"]["object_live_after"])

    def test_invalid_reference_count_is_rejected(self):
        for users in [0, -1, True, 1.5]:
            with self.subTest(users=users), self.assertRaises(ValueError):
                rt.ownership.consume_effect(users, semantics_assumed=True)

    def test_unknown_callback_precedes_assumed_destructor_effect(self):
        for extra in [dict(skb_shared=True,shared_skb_users=1,reference_semantics_assumed=True),
                      dict(w_old_equals_w_new=True), dict(cleanup_to_parser=True)]:
            c = rt.roundtrip(self.code,"changed",b"abcd",4,lifetime_assumed=True,
                             ownership_assumed=True,destructor_target_preserved=False,**extra)
            self.assertEqual(c["decision"], "unknown-destructor-target")
            self.assertFalse(c["conditional_compatible"])

    def test_cleanup_reference_retained_still_frees_wrapper(self):
        s = rt.ownership.OwnedState(kernel_free_semantics_assumed=True)
        s.share_skb(users=2); s.cleanup_to_parser()
        self.assertEqual(s.users[s.W_new["S"]], 1)
        self.assertFalse(s.W_new["live"])
        self.assertFalse(s.parser_receives())

    def test_ownership_prior_semantic_mutation_gaps(self):
        # These five mutants passed their relevant pre-review checks after
        # deliberately bypassing the artifact hash gate.
        cases=[("cleanup_target",0x3644,0x144000f5),
               ("destructor_mode1",0x57f0,0x8c840004),
               ("w_old_delay_receiver",0x37d8,0x03c32021),
               ("w_new_queue_stores",0x3800,0xae000018),
               ("constructor_mode0",0x6324,0xae01000c)]
        for check,pc,word in cases:
            with self.subTest(check=check):
                b=bytearray(self.ko); b[0x60+pc:0x64+pc]=word.to_bytes(4,"little")
                ev=rt.ownership.analyze(bytes(b),allow_mutated=True)
                self.assertFalse(ev["checks"][check])
                if check=="cleanup_target":
                    self.assertEqual(ev["cleanup"]["target"], "0x3a1c")

    def test_ownership_consume_argument_and_call_register_mutations(self):
        for pc,word in [(0x57b8,0x8c850008),(0x57c4,0x24430000),(0x57c8,0x0060f809)]:
            with self.subTest(pc=hex(pc)):
                b=bytearray(self.ko); b[0x60+pc:0x64+pc]=word.to_bytes(4,"little")
                ev=rt.ownership.analyze(bytes(b),allow_mutated=True)
                self.assertFalse(ev["checks"]["destructor_mode0"])

    def test_ownership_mode1_kfree_call_mutation(self):
        b=bytearray(self.ko); b[0x60+0x5800:0x64+0x5800]=bytes(4)
        ev=rt.ownership.analyze(bytes(b),allow_mutated=True)
        self.assertFalse(ev["checks"]["destructor_mode1"])

    def test_ownership_consume_lo_relocation_type_mutation(self):
        obj=host.parse_elf32(self.ko)
        off=host.reloc_file_offset(obj,0x57c4)
        b=bytearray(self.ko); info=int.from_bytes(b[off:off+4],"little")
        self.assertEqual(info&0xff,6)
        b[off:off+4]=((info&~0xff)|5).to_bytes(4,"little")
        ev=rt.ownership.analyze(bytes(b),allow_mutated=True)
        self.assertFalse(ev["checks"]["destructor_mode0"])

    def test_ownership_w_old_assignment_mutation(self):
        b = bytearray(self.ko); off = 0x60 + 0x3774
        self.assertEqual(b[off:off+4].hex(), "e8ff7e24")
        b[off:off+4] = bytes.fromhex("ecff7e24")  # -0x18 -> -0x14
        ev = rt.ownership.analyze(bytes(b), allow_mutated=True)
        self.assertFalse(ev["checks"]["w_old_assignment"])

    def test_ownership_w_old_receiver_mutation(self):
        b = bytearray(self.ko); off = 0x60 + 0x37D8
        self.assertEqual(b[off:off+4].hex(), "2120c003")
        b[off:off+4] = bytes.fromhex("21200002")  # a0=W_new instead of W_old
        ev = rt.ownership.analyze(bytes(b), allow_mutated=True)
        self.assertFalse(ev["checks"]["w_old_delay_receiver"])

    def test_ownership_destructor_binding_mutation(self):
        b = bytearray(self.ko); off = 0x60 + 0x634C
        self.assertEqual(b[off:off+4].hex(), "fc564224")
        b[off:off+4] = bytes.fromhex("00574224")  # 0x56fc -> 0x5700
        ev = rt.ownership.analyze(bytes(b), allow_mutated=True)
        self.assertFalse(ev["checks"]["destructor_binding"])

    def test_ownership_consume_skb_mutation(self):
        b = bytearray(self.ko); off = 0x60 + 0x57C8
        self.assertEqual(b[off:off+4].hex(), "09f84000")
        b[off:off+4] = bytes(4)
        ev = rt.ownership.analyze(bytes(b), allow_mutated=True)
        self.assertFalse(ev["checks"]["destructor_mode0"])

    def test_force_check_failure(self):
        with __import__("tempfile").TemporaryDirectory(prefix="rt-test-") as td:
            td = Path(td)
            p = subprocess.run([sys.executable, str(FW / "hi3861l_payload_roundtrip.py"),
                                "--json", str(td / "rt.json"), "--force-check-failure"],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            data = json.loads((td / "rt.json").read_text())
            self.assertFalse(data["checks"]["forced_failure"])

    def test_declared_length_requires_real_application_bytes(self):
        for app, length in [(b"", 4), (b"abcd", 48), (b"abcd", -1)]:
            with self.assertRaises(ValueError): rt.roundtrip(self.code, "invalid", app, length)

    def test_synthetic_payload_is_materialized_and_compared(self):
        for key in ["L4_version_G40", "L2_wakeup_G40", "L2_reset_G40"]:
            c = self.c[key]
            self.assertEqual(c["compare"]["synthetic_sink_bytes"], c["app_bytes"])
            self.assertTrue(c["compare"]["synthetic_same_bytes"])
            frame = bytes.fromhex(c["compare"]["synthetic_transport_bytes"])
            self.assertEqual(frame[0x40:0x40+c["length"]].hex(), c["app_bytes"])

    def test_logical_length_excess_is_not_physical_overread_proof(self):
        c = self.c["L4_G40_field_overrun"]
        self.assertEqual(c["length"], len(bytes.fromhex(c["app_bytes"])))
        self.assertEqual(c["mcu"]["span_node4"], 0x80)
        self.assertFalse(c["host"]["field_fits_after_header"])
        self.assertTrue(c["compare"]["sink_within_synthetic_backing"])
        self.assertTrue(c["compare"]["synthetic_same_bytes"])
        self.assertFalse(c["conditional_compatible"])

    def test_preclear_model_uses_instruction_bytes(self):
        b = bytearray(self.code); off = 0x48d138-0x40d3c0
        word = int.from_bytes(b[off:off+4], "little")
        b[off:off+4] = ((word & 0x000fffff) | (((-0x21)&0xfff)<<20)).to_bytes(4,"little")
        c = rt.roundtrip(bytes(b), "mask", b"abcd", 4, previous=(0,0x60,0,0))
        self.assertNotEqual(c["header"], "101e4000")
        self.assertEqual(c["host"]["header_len"], 0x42)

    def test_host_same_opcode_wrong_destination_is_not_compatible(self):
        b=bytearray(self.ko); off=0x60+0x5ef8
        word=int.from_bytes(b[off:off+4],"little")
        b[off:off+4]=((word & ~(31<<11)) | (4<<11)).to_bytes(4,"little")
        ev=rt.analyze(self.code, bytes(b), allow_mutated=True)
        self.assertTrue(ev["checks"]["host_advance_addu"])
        self.assertFalse(ev["checks"]["host_instruction_contract"])
        self.assertEqual(ev["cases"]["L4_version_G40"]["decision"], "unknown-host-instruction-contract")

    def test_transport_origin_is_separate_from_wrapper_identity(self):
        c=rt.roundtrip(self.code,"origin",b"abcd",4,transport_starts_at_mcu_h=False,lifetime_assumed=True,ownership_assumed=True)
        self.assertEqual(c["decision"],"unknown-boundary")
        self.assertIsNone(c["compare"]["synthetic_same_bytes"])

    def test_wrapper_writer_local_mode0_identity(self):
        w=self.ev["wrapper_identity"]
        self.assertTrue(all(w["checks"].values()))
        self.assertEqual(w["mode0_constructor"]["header_pointer"],w["mode0_constructor"]["original_data"])
        result=rt.wi.conversion_mode0(host.parse_elf32(self.ko),data_pointer=0x987654,length=128)
        self.assertEqual((result["header_pointer"],result["length"],result["mode"]),(0x987654,128,0))

    def test_section_symbol_addend_resolves_ops_callbacks(self):
        w=self.ev["wrapper_identity"]
        self.assertEqual([x["offset"] for x in w["data_relocations"]],[0x1cfc,0x63e4])
        self.assertEqual(w["address_references"]["bus_ops_arg"]["offset"],0x114)
        self.assertEqual(w["address_references"]["adapt_ops_arg"]["offset"],0x120)

    def test_mutated_data_callback_fails_without_function_changes(self):
        b=bytearray(self.ko); o=host.parse_elf32(self.ko)
        sec=next(s for s in o["sections"] if s["name"]==".data")
        off=sec["file_offset"]+0x138
        b[off:off+4]=(0x628c).to_bytes(4,"little")
        w=rt.wi.analyze(bytes(b))
        self.assertTrue(w["checks"]["reviewed_functions"])
        self.assertFalse(w["checks"]["adapt_ops_allocator"])

    def test_mutated_wrapper_store_fails_local_proof(self):
        b=bytearray(self.ko); off=0x60+0x6314
        word=int.from_bytes(b[off:off+4],"little")
        b[off:off+4]=((word&0xffff0000)|4).to_bytes(4,"little")
        with self.assertRaises(ValueError): rt.wi.analyze(bytes(b))

    def life_mutate_word(self, addr, transform):
        b=bytearray(self.ko); off=0x60+addr
        word=int.from_bytes(b[off:off+4],"little")
        b[off:off+4]=transform(word).to_bytes(4,"little")
        return bytes(b)

    def test_failure_branch_destination_is_decoded(self):
        b=self.life_mutate_word(0x3644,lambda w:(w&0xffff0000)|((w+1)&0xffff))
        ev=rt.lifetime.analyze(b,allow_mutated=True)
        self.assertEqual(ev["failure"]["target"],"0x3a1c")
        self.assertFalse(ev["checks"]["failure_branch"])

    def test_sg_load_register_role_is_checked(self):
        b=self.life_mutate_word(0x94f0,lambda w:(w&~(31<<16))|(7<<16))
        ev=rt.lifetime.analyze(b,allow_mutated=True)
        self.assertEqual(ev["sg"]["destination"]["offset"],-24)
        self.assertFalse(ev["checks"]["sg_destination_is_wrapper0"])

    def test_sg_load_opcode_is_checked(self):
        b=self.life_mutate_word(0x94f0,lambda w:(w&0x03ffffff)|(9<<26))
        ev=rt.lifetime.analyze(b,allow_mutated=True)
        self.assertFalse(ev["checks"]["sg_destination_is_wrapper0"])

    def test_sg_call_delay_is_instruction_checked(self):
        b=self.life_mutate_word(0x95cc,lambda w:0x00003821) # move a3,zero
        ev=rt.lifetime.analyze(b,allow_mutated=True)
        self.assertFalse(ev["checks"]["delay_slots"])

    def test_lifetime_wrapper_evidence_error_fails_closed(self):
        from unittest.mock import patch
        for result in [{"checks":{}},{"checks":{},"error":"missing"}]:
            with patch.object(rt.lifetime.wi,"analyze",return_value=result):
                ev=rt.lifetime.analyze(self.ko)
                self.assertFalse(ev["checks"]["wrapper_identity_local"])
        with patch.object(rt.lifetime.wi,"analyze",side_effect=ValueError("missing")):
            ev=rt.lifetime.analyze(self.ko)
            self.assertFalse(ev["checks"]["wrapper_identity_local"])

    def test_sg_named_low_relocation_type_is_checked(self):
        obj=host.parse_elf32(self.ko); off=host.reloc_file_offset(obj,0x95c4)
        b=bytearray(self.ko); info=int.from_bytes(b[off:off+4],"little")
        b[off:off+4]=((info&~255)|5).to_bytes(4,"little")
        ev=rt.lifetime.analyze(bytes(b),allow_mutated=True)
        self.assertFalse(ev["checks"]["named_call_pairs"])

    def test_multi_entry_sg_source_walk_uses_first_and_next_entries(self):
        obj=host.parse_elf32(self.ko)
        for n in [1,2,31,32]:
            values=[(0x300000+i*0x1000,[0x60,0x40,0x80][i%3]) for i in range(n)]
            m=rt.lifetime.sg_source_model(obj,values)
            self.assertEqual(m["entries"],[{"destination":d,"length":length} for d,length in values])
            self.assertEqual(m["descriptor_length_sum"],sum(length for _,length in values))
            self.assertEqual(m["total_from_wrapper_reload"],m["descriptor_length_sum"])

    def test_next_entry_load_mutation_changes_concrete_model(self):
        b=self.life_mutate_word(0x9534,lambda w:w&0xffff0000)
        obj=host.parse_elf32(b)
        m=rt.lifetime.sg_source_model(obj,[(0x300000,96),(0x301000,64)])
        self.assertEqual(m["entries"][1]["length"],0x301000)
        self.assertNotEqual(m["descriptor_length_sum"],m["total_from_wrapper_reload"])
        ev=rt.lifetime.analyze(b,allow_mutated=True)
        self.assertFalse(ev["checks"]["multi_entry_sg_sources"])

    def test_request_rw_flags_are_instruction_backed(self):
        obj=host.parse_elf32(self.ko)
        self.assertEqual(rt.lifetime.request_direction_model(obj,0)["data_flags"],0x200)
        self.assertEqual(rt.lifetime.request_direction_model(obj,1)["request_rw_bit31"],1)
        b=self.life_mutate_word(0x8d60,lambda w:(w&0xffff0000)|0x200)
        ev=rt.lifetime.analyze(b,allow_mutated=True)
        self.assertFalse(ev["checks"]["request_rw_direction"])

    def test_bad_sg_contract_cannot_leave_compatible_roundtrip(self):
        b=self.life_mutate_word(0x94f0,lambda w:(w&~(31<<16))|(7<<16))
        ev=rt.analyze(self.code,b,allow_mutated=True)
        c=ev["cases"]["L4_version_G40"]
        self.assertEqual(c["decision"],"unknown-host-lifetime")
        self.assertFalse(c["compare"]["same_bytes"])

    def test_callback_load_and_actual_call_are_distinct(self):
        a=self.ev["alias_effects"]
        pairs={(x["load_site"],x["site"]) for x in a["callback_edges"]}
        self.assertIn(("0x37d0","0x37d4"),pairs)
        self.assertNotIn(("0x37bc","0x37bc"),pairs)

    def test_eviction_callback_receives_old_wrapper(self):
        e=next(x for x in self.ev["alias_effects"]["callback_edges"] if x["site"]=="0x37d4")
        self.assertEqual(e["receiver"],"W_old")
        self.assertEqual(e["instructions"][-1]["bytes"],"2120c003")

    def test_parser_guards_exclude_callbacks_at_type1_mode0_entry(self):
        obj=host.parse_elf32(self.ko)
        for typ,mode,call in [(1,0,None),(0,0,None),(2,0,None),(3,0,"0x5ddc"),(1,1,"0x5ec8")]:
            g=rt.alias_effects.parser_guard_model(obj,typ,mode)
            self.assertEqual(g["call_site"],call)

    def test_guard_mutation_changes_branch_model(self):
        b=self.life_mutate_word(0x5dd0,lambda w:(w&0x03ffffff)|(4<<26))
        g=rt.alias_effects.parser_guard_model(host.parse_elf32(b),1,0)
        self.assertEqual(g["call_site"],"0x5ddc")
        ev=rt.alias_effects.analyze(b,allow_mutated=True)
        self.assertFalse(ev["checks"]["parser_entry_guard_cases"])

    def test_constructor_callback_binding_is_local(self):
        a=self.ev["alias_effects"]
        self.assertEqual(a["callback_binding"]["reference"]["offset"],0x56fc)
        self.assertTrue(a["checks"]["constructor_callback_bound"])
        self.assertIn("consume_skb",a["local_callback_summary"]["mode0"])

    def test_partial_stores_preserve_unwritten_bytes(self):
        s=rt.alias_effects.AliasState();s.byte_half_store(0,0x11223344)
        self.assertEqual(s.w[0],0x400044)
        s.byte_half_store(2,0xaabb,2)
        self.assertEqual(s.w[0],0xaabb0044)
        self.assertEqual([e["width"] for e in s.effects],[1,2])
        with self.assertRaises(ValueError):s.byte_half_store(1,0xabcd,2)

    def test_alias_store_uses_encoded_register_and_stack_reload(self):
        s=rt.alias_effects.AliasState();s.stack_reload_alias(0x12345678)
        self.assertEqual(s.w[0],0x12345678)
        self.assertEqual([t["word"] for t in s.trace],["0xafa40000","0x8fa80000","0xad050000"])
        self.assertEqual(s.effects[-1]["object"],"W")

    def test_unknown_call_invalidates_without_invented_poison(self):
        s=rt.alias_effects.AliasState();s.unknown_call_write()
        self.assertIsNone(s.w[0]);self.assertIsNone(s.w[8]);self.assertIsNone(s.s[0xa4])
        self.assertEqual(s.effects[-1]["kind"],"unknown")

    def test_lifetime_legacy_override_requires_explicit_assumption(self):
        with self.assertRaises(ValueError):
            rt.roundtrip(self.code,"bypass",b"abcd",4,lifetime_stable=True,lifetime_assumed=False)
        c=rt.roundtrip(self.code,"off",b"abcd",4,lifetime_stable=False,lifetime_assumed=True)
        self.assertEqual(c["decision"],"unknown-wrapper-lifetime")
        self.assertFalse(c["host_lifetime"]["preserved_assumption"])

    def test_unsupported_effect_opcode_fails_closed(self):
        s=rt.alias_effects.AliasState()
        with self.assertRaises(ValueError):s.execute([0xffffffff])
        self.assertTrue(s.unknown);self.assertIsNone(s.w[0])


if __name__ == "__main__":
    unittest.main()
