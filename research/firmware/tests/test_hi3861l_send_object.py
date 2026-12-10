"""Regression tests for the send-object/queue reconstruction.

These tests intentionally mutate the exact instruction sites that carry the
pointer, length, headroom and branch conditions.  A summary/expected-value
pair alone would not catch those changes.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

FW = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FW))
import hi3861l_send_arithmetic as arithmetic
import hi3861l_send_object as send  # noqa: E402


class SendObjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = (FW / "analysis/hi3861_code.bin").read_bytes()
        cls.ev = send.analyze(cls.code)

    def test_input_and_sites(self):
        self.assertEqual(self.ev["inputs"]["code"]["sha256"], send.CODE_SHA)
        self.assertTrue(self.ev["checks"]["sites_exact"])
        self.assertTrue(self.ev["checks"]["no_unknown_in_analyzed_functions"])

    def test_copy_destination_is_54(self):
        ins = send.get_insn(self.code, 0x48D0F4)
        self.assertEqual(ins["text"], "c.lw a0, 0x54(s0)")
        self.assertEqual(self.ev["symbolic_model"]["copy_destination"], "B + 0x40")
        field = next(f for f in self.ev["object_fields"] if f["offset"] == "0x54")
        self.assertIn("inline offset", field["note"])

    def test_allocator_headroom_and_capacity(self):
        self.assertEqual(self.ev["symbolic_model"]["capacity"], "L + 0x5f bytes")
        self.assertTrue(self.ev["checks"]["headroom_is_40"])
        self.assertIn("0x40", self.ev["allocation_model"]["headroom"])

    def test_header_fields(self):
        h = self.ev["header"]["examples"]
        self.assertEqual(h["version_len4_seq0"]["header_hex"], "101e4000")
        self.assertEqual(h["wakeup_len2_seq0"]["header_hex"], "101e2000")
        self.assertEqual(h["version_len4_seq0"]["offset_byte_value"], 0x3C)
        self.assertEqual(h["version_len4_seq0"]["payload_start"], "node[0] + 4 + 0x3c = node[0] + 0x40")
        self.assertEqual(h["formula_G24_len4_seq0"]["header_hex"], "10104000")
        self.assertEqual(h["formula_G24_len4_seq0"]["payload_start"], "node[0] + 4 + 0x20 = node[0] + 0x24")

    def test_queue_condition_and_list(self):
        q = self.ev["queue"]
        self.assertIn("status == 5", q["branch"]["queue_condition"])
        self.assertIn("0xebcfc", q["branch"]["queue_condition"])
        self.assertTrue(self.ev["checks"]["queue_status_branch"])
        self.assertTrue(self.ev["checks"]["queue_flag_branch"])
        self.assertEqual(q["list_append"]["head"], "0xeb2b0")
        self.assertEqual(q["list_append"]["node_links"], ["+0x1c", "+0x20"])

    def test_node4_is_padded_span_not_pointer(self):
        fields = {f["name"]: f for f in self.ev["node_fields"]}
        self.assertIn("numeric padded span", fields["padded_span_length"]["note"])
        self.assertIn("independent of B", self.ev["symbolic_model"]["node4_note"])

    def test_reset_helper(self):
        h = self.ev["helpers"]["reset_flag_helper"]["semantics"]
        self.assertIn("0xe1c18", h)
        self.assertIn("0xe1c80", h)
        self.assertIn("status != 1 return 0", h)

    def test_reason_getter(self):
        h = self.ev["helpers"]["reason_getter"]["semantics"]
        self.assertEqual(h, "return *(u32*)0xe1c14")

    def test_mutation_copy_pointer_offset_rejected(self):
        code = bytearray(self.code)
        off = send.off(0x48D0F4)
        code[off:off + 2] = bytes.fromhex("6844")  # c.lw a0,0x4c(s0)
        with self.assertRaises(ValueError):
            send.analyze(bytes(code))

    def test_mutation_pointer_store_offset_rejected(self):
        code = bytearray(self.code)
        off = send.off(0x48D12A)
        code[off:off + 2] = bytes.fromhex("7cc4")  # c.sw a5,0x4c(s0)
        with self.assertRaises(ValueError):
            send.analyze(bytes(code))

    def test_mutation_header_store_width_rejected(self):
        code = bytearray(self.code)
        off = send.off(0x48D488)
        code[off:off + 4] = bytes.fromhex("a321b400")  # sw a1,3(s0), not sb
        with self.assertRaises(ValueError):
            send.analyze(bytes(code))

    def test_mutation_reset_status_rejected(self):
        code = bytearray(self.code)
        off = send.off(0x422440)
        code[off:off + 4] = bytes.fromhex("6399f400")  # wrong branch displacement
        with self.assertRaises(ValueError):
            send.analyze(bytes(code))

    def test_g_plus_length_register_trace(self):
        r = arithmetic.adjustment(self.code, 0x1040, 4, 0x40)
        self.assertEqual(r["header_pointer"], 0x1000)
        self.assertEqual(r["object_0c"], 0x44)
        self.assertEqual(r["node4"], 0x60)
        add = next(i for i in r["trace"] if i["runtime"] == "0x48d12c")
        self.assertEqual(add["a0"], 0x44)
        self.assertEqual(add["a5"], 0x1000)

    def test_node4_independent_of_buffer_base(self):
        for p in (0x1040, 0x2040, 0x100040):
            self.assertEqual(arithmetic.adjustment(self.code,p,2,0x40)["node4"],0x60)

    def test_flag_controls_rounding(self):
        r = arithmetic.adjustment(self.code,0x1040,4,0x24)
        self.assertEqual(r["header_pointer"],0x101c)
        self.assertEqual(r["object_0c"],0x28)
        self.assertEqual(r["node4"],0x40)
        self.assertEqual(arithmetic.adjustment(self.code,0x1040,4,0x24,False)["node4"],0x28)

    def test_header_preserves_high_byte1_bits(self):
        for previous in (0,0x20,0x80,0xe0):
            r = arithmetic.header(self.code,4,previous=(255,previous,255,255))
            self.assertEqual(r["bytes"], [0x10,previous|0x1e,0x40,0])

    def test_header_offset_truncation_and_sequence_wrap(self):
        r = arithmetic.header(self.code,4,g=0x80,seq=255)
        self.assertEqual(r["bytes"], [0x10,0x1e,0x4f,0])
        self.assertEqual(r["next_seq"],0)
        # Encoded offset60 does not imply actual G128.
        self.assertNotEqual(4+((r["bytes"][1]&31)<<1),0x80)

    def test_mutation_g_add_register_rejected(self):
        code=bytearray(self.code)
        offset=send.off(0x48D12C)
        code[offset:offset+2]=bytes.fromhex("ba97") # c.add a5,a4 instead of a0,a4
        with self.assertRaises(ValueError):
            send.analyze(bytes(code))

    def test_mutation_rounding_mask_rejected(self):
        code=bytearray(self.code)
        offset=send.off(0x48CFDC)
        code[offset:offset+2]=bytes.fromhex("c19b") # mask -16 instead of -32
        with self.assertRaises(ValueError):
            send.analyze(bytes(code))

    def test_mutation_header_preserve_mask_rejected(self):
        code=bytearray(self.code)
        offset=send.off(0x48D4C0)
        code[offset:offset+2]=bytes.fromhex("c19b")
        with self.assertRaises(ValueError):
            send.analyze(bytes(code))

    def test_copy_semantics_are_explicit_assumption(self):
        copy=self.ev["send_flow"]["copy"]
        self.assertIn("L1",copy["confidence"])
        self.assertIn("if helper",copy["synchronous_copy_assumption"])

    def test_mutation_reason_adjustment_guard_rejected(self):
        code=bytearray(self.code)
        offset=send.off(0x41BCB8)
        code[offset:offset+4]=bytes.fromhex("930734ff") # lower bound -13 instead of -12
        with self.assertRaises(ValueError):
            send.analyze(bytes(code))

    def test_force_check_failure(self):
        with tempfile.TemporaryDirectory(prefix="send-object-test-") as td:
            td = Path(td)
            p = subprocess.run(
                [sys.executable, str(FW / "hi3861l_send_object.py"),
                 "--json", str(td / "s.json"), "--helpers", str(td / "h.json"),
                 "--asm", str(td / "s.asm"), "--force-check-failure"],
                capture_output=True, text=True)
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            data = json.loads((td / "s.json").read_text())
            self.assertFalse(data["checks"]["forced_failure"])
            self.assertTrue(data["checks"]["code_sha256"])


if __name__ == "__main__":
    unittest.main()
