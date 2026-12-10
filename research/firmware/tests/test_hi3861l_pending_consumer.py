"""Mutation-sensitive tests for the 0xeb2b0 pending consumer."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

FW = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FW))
import hi3861l_pending_consumer as pc  # noqa: E402


class PendingConsumerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = (FW / "analysis/hi3861_code.bin").read_bytes()
        cls.ev = pc.analyze(cls.code)

    def test_inputs_and_cfg(self):
        self.assertTrue(self.ev["checks"]["code_sha256"])
        self.assertTrue(self.ev["checks"]["sites_exact"])
        self.assertTrue(self.ev["checks"]["no_unknown_in_analyzed_functions"])
        self.assertEqual(len(self.ev["functions"]["consumer"]["blocks"]), 25)

    def test_container_sentinel(self):
        c = self.ev["container"]
        self.assertEqual(c["sentinel"], "0xeb2b0")
        self.assertIn("head.next=head", c["init"])
        self.assertEqual(c["append"], "0x48d31a; node links +0x1c/+0x20; count +8")
        self.assertEqual(c["pop"], "0x48d394; removes link at head+4 and returns link-0x1c")

    def test_consumer_pops_pending(self):
        c = self.ev["consumer"]
        self.assertEqual(c["pop_call"], "0x48dae8 with a0=0xeb2b0")
        self.assertTrue(self.ev["checks"]["consumer_pop_target"])
        self.assertTrue(self.ev["checks"]["consumer_span_target"])
        self.assertTrue(self.ev["checks"]["consumer_limit_32"])

    def test_span_uses_node4_not_node0(self):
        s = self.ev["span"]
        self.assertFalse(s["node0_read"])
        self.assertTrue(self.ev["checks"]["span_uses_node4"])
        self.assertEqual(self.ev["models"]["single_v4_g40"]["spans"], [0x60])
        self.assertEqual(self.ev["models"]["single_v2_g40"]["spans"], [0x60])
        self.assertEqual(self.ev["models"]["single_v4_g24"]["spans"], [0x40])
        self.assertEqual(self.ev["models"]["node4_formula"], {"L4_G40": 0x60, "L2_G40": 0x60, "L4_G24": 0x40})

    def test_table_entries_and_submit_words(self):
        one = self.ev["models"]["single_v4_g40"]
        self.assertEqual(one["table_0xebd00"]["count_at_0x00"], 1)
        self.assertEqual(one["table_0xebd00"]["total_at_0x04"], 0x60)
        self.assertEqual(one["table_0xebd00"]["entries"][0]["span_at_+8"], 0x60)
        self.assertEqual(one["table_0xebd00"]["entries"][0]["node_ptr_at_+c"], "node")
        self.assertEqual(one["submit_words"], [3])
        many = self.ev["models"]["32_nodes"]
        self.assertEqual(many["table_0xebd00"]["count_at_0x00"], 32)
        self.assertEqual(many["table_0xebd00"]["total_at_0x04"], 0xC00)
        self.assertEqual(many["submit_words"], [0x03030303]*8+[0])
        four=pc.consumer_model([[0x20],[0x40],[0x60],[0x80]],self.code)
        self.assertEqual(four["submit_words"], [0x04030201,0])

    def test_submit_current_flags_skip_pointer(self):
        s = self.ev["submit"]
        self.assertEqual(s["current_descriptor_flags"], {"0x10": 0, "0x51": 1})
        self.assertIn("0x11b830", s["total_store"])
        self.assertIn("0x40340140", s["count_copy"])
        writes = s["model"]["writes"]
        self.assertFalse(any(w["addr"] == "0x4034013c" for w in writes))
        self.assertTrue(any(w["addr"].startswith("0x40340140") for w in writes))

    def test_wait_side_and_task_entry(self):
        w = self.ev["wait_side"]
        self.assertEqual(w["task_entry"], "0x48e0a8, registered at 0x48e064")
        self.assertEqual(w["consumer_call"], "0x48da66 at 0x48e0d2")
        self.assertTrue(self.ev["checks"]["wait_consumer_target"])

    def test_G_setter_and_header_consistency(self):
        self.assertEqual(self.ev["G"]["setter_bit"], 20)
        self.assertEqual(self.ev["G"]["observed_setter_value"], 0x24)
        self.assertTrue(self.ev["checks"]["G_only_getter_setter_refs"])
        self.assertTrue(self.ev["G"]["setter_bit_tests"]["bit20_true"])
        self.assertTrue(self.ev["G"]["setter_bit_tests"]["bit21_false"])
        self.assertTrue(self.ev["checks"]["header_G40_same"])
        self.assertTrue(self.ev["checks"]["header_G24_same"])
        self.assertTrue(self.ev["checks"]["header_G80_truncated"])
        self.assertTrue(self.ev["checks"]["header_G_mismatch"])

    def test_mutation_span_base_rejected(self):
        code = bytearray(self.code)
        o = pc.send.off(0x48D416)
        code[o:o + 2] = bytes.fromhex("0105")  # c.addi a0,0 -> node+0
        with self.assertRaises(ValueError):
            pc.analyze(bytes(code))

    def test_mutation_table_pointer_offset_rejected(self):
        code = bytearray(self.code)
        o = pc.send.off(0x48DAFE)
        code[o:o + 4] = bytes.fromhex("23a46701")  # table +8, not +0xc
        with self.assertRaises(ValueError):
            pc.analyze(bytes(code))

    def test_mutation_pop_base_rejected(self):
        code = bytearray(self.code)
        o = pc.send.off(0x48D3AA)
        code[o:o + 4] = bytes.fromhex("938447ff")  # node base link-0xc
        with self.assertRaises(ValueError):
            pc.analyze(bytes(code))

    def test_mutation_limit_rejected(self):
        code = bytearray(self.code)
        o = pc.send.off(0x48DB10)
        code[o:o + 4] = bytes.fromhex("93070001")  # 16 nodes
        with self.assertRaises(ValueError):
            pc.analyze(bytes(code))

    def test_mutation_sentinel_rejected(self):
        code = bytearray(self.code)
        o = pc.send.off(0x48DD42)
        code[o:o + 2] = bytes.fromhex("dcc1")  # wrong base
        with self.assertRaises(ValueError):
            pc.analyze(bytes(code))

    def test_mutation_submit_mmio_rejected(self):
        code = bytearray(self.code)
        o = pc.send.off(0x490E9A)
        code[o:o + 6] = bytes.fromhex("1f0744013440")  # 0x40340144
        with self.assertRaises(ValueError):
            pc.analyze(bytes(code))

    def test_partial_group_zero_padding(self):
        for count,want in [(3,[0x00030303]),(5,[0x03030303,3]),(31,[0x03030303]*7+[0x00030303])]:
            self.assertEqual(pc.consumer_model([[0x60]]*count,self.code)["submit_words"],want)

    def test_zero_count_submit_still_reads_zero_word(self):
        ev=pc.consumer_model([],self.code)
        self.assertEqual(ev["submit_words"],[0])
        self.assertEqual(ev["descriptor"]["offset_0x11_count_bytes"],[])

    def test_sb_count_byte_truncation(self):
        ev=pc.consumer_model([[0x2000]],self.code)
        self.assertEqual(ev["descriptor"]["offset_0x11_count_bytes"],[0])
        self.assertEqual(ev["submit_words"],[0])

    def test_submit_count_limit_stops_before_copy(self):
        ev=pc.submit_model(65,0x60,{"offset_0x10":1,"offset_0x51":1},pointer=0x1234,code=self.code)
        self.assertEqual(ev["return_value"],0x80001280)
        self.assertEqual(ev["writes"],[])
        self.assertIsNone(ev["descriptor_copied_to"])

    def test_submit_copy_failure_has_no_later_writes(self):
        ev=pc.submit_model(4,0x60,{"offset_0x10":1,"offset_0x51":1},
                           count_bytes=[1,2,3,4],copy_result=1,code=self.code)
        self.assertEqual(ev["return_value"],-1)
        self.assertEqual(ev["writes"],[])
        self.assertEqual(ev["count_words_written"],0)

    def test_count_loop_pretests_before_body(self):
        trace=self.ev["models"]["single_v4_g40"]["submit_loop_trace"]
        pcs=[i["runtime"] for i in trace]
        self.assertLess(pcs.index("0x490e92"),pcs.index("0x490e82"))
        self.assertTrue(next(i for i in trace if i["runtime"]=="0x490e92")["taken"])

    def test_mutation_submit_load_width_rejected(self):
        code=bytearray(self.code);o=pc.send.off(0x490E86)
        code[o:o+4]=bytes.fromhex("03c61601") # lbu replaces lw
        with self.assertRaises(ValueError):pc.analyze(bytes(code))

    def test_mutation_submit_step_rejected(self):
        code=bytearray(self.code);o=pc.send.off(0x490E8E)
        code[o:o+2]=bytes.fromhex("8907") # c.addi a5,2
        with self.assertRaises(ValueError):pc.analyze(bytes(code))

    def test_mutation_copy_failure_branch_rejected(self):
        code=bytearray(self.code);o=pc.send.off(0x490E4E)
        code[o:o+2]=bytes.fromhex("19e5")
        with self.assertRaises(ValueError):pc.analyze(bytes(code))

    def test_mutation_setter_sign_branch_rejected(self):
        code=bytearray(self.code);o=pc.send.off(0x48DBDA)
        code[o:o+4]=bytes.fromhex("63d50700")
        with self.assertRaises(ValueError):pc.analyze(bytes(code))

    def test_force_check_failure(self):
        with tempfile.TemporaryDirectory(prefix="pending-test-") as td:
            td = Path(td)
            p = subprocess.run(
                [sys.executable, str(FW / "hi3861l_pending_consumer.py"),
                 "--json", str(td / "p.json"), "--asm", str(td / "p.asm"),
                 "--force-check-failure"],
                capture_output=True, text=True)
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            data = json.loads((td / "p.json").read_text())
            self.assertFalse(data["checks"]["forced_failure"])
            self.assertTrue(data["checks"]["code_sha256"])


if __name__ == "__main__":
    unittest.main()
