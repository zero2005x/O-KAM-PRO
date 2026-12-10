"""Mutation-sensitive tests for submit control region and completion graph."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

FW = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FW))
import hi3861l_callback_paths as paths
import hi3861l_submit_completion as sc  # noqa: E402


class SubmitCompletionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = (FW / "analysis/hi3861_code.bin").read_bytes()
        cls.ev = sc.analyze(cls.code)

    def test_inputs_sites_cfg(self):
        self.assertTrue(self.ev["checks"]["code_sha256"])
        self.assertTrue(self.ev["checks"]["sites_exact"])
        self.assertTrue(self.ev["checks"]["no_unknown_in_analyzed_functions"])
        self.assertEqual(len(self.ev["functions"]["completion"]["blocks"]), 17)

    def test_control_region_refs(self):
        c = self.ev["control_region"]
        self.assertEqual(c["0x11b5a0"]["refs"]["lli"], ["0x00490e42"])
        self.assertEqual(c["0x11b800"]["refs"]["lli"], ["0x00490e54"])
        self.assertEqual(c["0x4034013c"]["refs"]["lli"], ["0x004832e4", "0x00490e68"])
        self.assertEqual(c["0x40340140"]["refs"]["lli"], ["0x00490e9a"])
        self.assertIn("not ruled out", c["0x11b5a0"]["read"])

    def test_control_constant_15_and_pointer_skip(self):
        self.assertTrue(self.ev["checks"]["control_init_15"])
        self.assertEqual(self.ev["control_region"]["0x4034013c"]["writers"],
                         ["0x4832ec: constant 0x15 in 0x483246, caller 0x487048",
                          "0x490e6e: conditional s0+0xc"])
        self.assertTrue(self.ev["checks"]["control_copy_len"])
        self.assertTrue(self.ev["checks"]["pump_channel_cb_48ce78"])

    def test_callback_table_order_and_registration(self):
        cb = self.ev["callback_graph"]
        self.assertEqual([x["callback"] for x in cb["tables"][0]["slots"]],
                         ["0x0048d5b2", "0x0048d296", "0x0048d20c", "0x0048d7e0",
                          "0x0048d946", "0x0048db96", "0x0048d21e"])
        self.assertTrue(self.ev["checks"]["callback_slots_same"])
        self.assertTrue(self.ev["checks"]["callback_reg_target"])
        self.assertTrue(self.ev["checks"]["callback_reg2_target"])
        self.assertIn("ROM-dependent", cb["trigger"])

    def test_serializer_reads_node0_and_node4(self):
        s = self.ev["serializer"]
        self.assertEqual(s["table"], "0xebd00")
        self.assertIn("node+0", s["entry_copy"])
        self.assertIn("node+4", s["entry_copy"])
        self.assertTrue(self.ev["checks"]["serializer_entry_node0"])
        self.assertTrue(self.ev["checks"]["serializer_entry_node4"])
        self.assertTrue(self.ev["checks"]["serializer_index_unit"])
        self.assertTrue(self.ev["checks"]["serializer_commit_target"])
        self.assertTrue(self.ev["checks"]["serializer_pad_target"])

    def test_completion_pump_and_free_chain(self):
        c = self.ev["completion"]
        self.assertIn("channel+0x10(node)", c["per_entry"])
        self.assertIn("clear table+0xc", c["per_entry"])
        self.assertIn("0x48dca4", c["callback"])
        self.assertTrue(self.ev["checks"]["pump_callback_plus10"])
        self.assertTrue(self.ev["checks"]["pump_clears_entry"])
        self.assertTrue(self.ev["checks"]["pump_clears_count"])
        self.assertTrue(self.ev["checks"]["completion_free_target"])
        self.assertTrue(self.ev["checks"]["free_append_target"])

    def test_ownership_states(self):
        o = self.ev["ownership"]
        self.assertIn("no free/relink", o["consumer"])
        self.assertIn("ignores return", o["submit"])
        self.assertIn("does not clear table", o["serializer_callback"])
        self.assertIn("clears table entry", o["completion_callback"])
        self.assertIn("recovery unknown", o["failure"])
        self.assertIn("no exclusive guard", o["race"])

    def test_mutation_serializer_span_rejected(self):
        code = bytearray(self.code)
        o = sc.off(0x48D58E)
        code[o:o + 4] = bytes.fromhex("83260900")  # reads node+0 as span
        with self.assertRaises(ValueError):
            sc.analyze(bytes(code))

    def test_mutation_serializer_header_rejected(self):
        code = bytearray(self.code)
        o = sc.off(0x48D592)
        code[o:o + 4] = bytes.fromhex("03264900")  # reads node+4 as header
        with self.assertRaises(ValueError):
            sc.analyze(bytes(code))

    def test_mutation_pump_clear_rejected(self):
        code = bytearray(self.code)
        o = sc.off(0x48D30C)
        code[o:o + 4] = bytes.fromhex("23260a00")  # wrong base
        with self.assertRaises(ValueError):
            sc.analyze(bytes(code))

    def test_mutation_completion_free_rejected(self):
        code = bytearray(self.code)
        o = sc.off(0x48CE98)
        code[o:o + 4] = bytes.fromhex("ef00d060")  # same target; site only catches exact bytes
        # Change the call target instead.
        code[o:o + 4] = bytes.fromhex("ef00d061")
        with self.assertRaises(ValueError):
            sc.analyze(bytes(code))

    def test_mutation_callback_slot_rejected(self):
        code = bytearray(self.code)
        o = sc.off(0x48DD70)
        code[o:o + 2] = bytes.fromhex("3ec2")
        with self.assertRaises(ValueError):
            sc.analyze(bytes(code))

    def test_mutation_submit_copy_target_rejected(self):
        code = bytearray(self.code)
        o = sc.off(0x490E48)
        code[o:o + 4] = bytes.fromhex("efa0b69c")
        with self.assertRaises(ValueError):
            sc.analyze(bytes(code))

    def test_mutation_control_15_rejected(self):
        code = bytearray(self.code)
        o = sc.off(0x4832EA)
        code[o:o + 2] = bytes.fromhex("5947")  # 0x16
        with self.assertRaises(ValueError):
            sc.analyze(bytes(code))

    def test_second_callback_table_has_instruction_trace(self):
        second=self.ev["callback_graph"]["tables"][1]
        self.assertEqual(second["table_base"],"sp+0x10")
        self.assertIn("0x48de02",[i["runtime"] for i in second["construction_trace"]])

    def test_mutation_second_table_target_rejected(self):
        code=bytearray(self.code);o=sc.off(0x48DDFC)
        code[o:o+6]=bytes.fromhex("9f07b4d54800")
        with self.assertRaises(ValueError):sc.analyze(bytes(code))

    def test_mutation_second_table_store_rejected(self):
        code=bytearray(self.code);o=sc.off(0x48DE02)
        code[o:o+2]=bytes.fromhex("3eca") # duplicate sp+14, miss sp+10
        with self.assertRaises(ValueError):sc.analyze(bytes(code))

    def test_null_completion_does_not_recycle(self):
        route=paths.completion(self.code,False)
        self.assertFalse(route["append_pool_call"])
        self.assertEqual(route["calls"],[])

    def test_default_type_has_no_resource_helper(self):
        route=paths.completion(self.code,True,7)
        self.assertTrue(route["append_pool_call"])
        self.assertEqual(route["resource_calls"],[])

    def test_type0_calls_resource_then_node_pool(self):
        route=paths.completion(self.code,True,0)
        self.assertEqual([x["target"] for x in route["calls"]],["0x48ce52","0x48dca4"])

    def test_missing_channel_or_callback_still_clears_slot(self):
        for channel,callback in [(False,True),(True,False)]:
            route=paths.pump_slot(self.code,channel,callback)
            self.assertEqual(route["callback_calls"],[])
            self.assertTrue(route["entry_cleared"])

    def test_serializer_index_is_per_block_and_tail_is_in_range(self):
        req=paths.block_requests(self.code,[(0x1000,0x60),(0x2000,0x40)])
        self.assertEqual([x["index"] for x in req],[0,1])
        self.assertEqual([x["pointer"] for x in req],[0x1000,0x2000])
        self.assertEqual([x["length"] for x in req],[0x60,0x40])
        self.assertIn(0x48D64C,[i["addr"] for i in self.ev["functions"]["serializer"]["instructions"]])

    def test_mutation_serializer_index_step_rejected(self):
        code=bytearray(self.code);o=sc.off(0x48D588)
        code[o:o+4]=bytes.fromhex("93872500") # +2 instead of +1
        with self.assertRaises(ValueError):sc.analyze(bytes(code))

    def test_graph_endpoints_are_declared(self):
        graph=self.ev["graph"];nodes=set(graph["nodes"])
        for edge in graph["edges"]:
            self.assertIn(edge["from"],nodes)
            self.assertIn(edge["to"],nodes)
        self.assertFalse(any(e["from"]=="table" and e["to"]=="submit" for e in graph["edges"]))

    def test_force_check_failure(self):
        with tempfile.TemporaryDirectory(prefix="submit-test-") as td:
            td = Path(td)
            p = subprocess.run(
                [sys.executable, str(FW / "hi3861l_submit_completion.py"),
                 "--json", str(td / "s.json"), "--asm", str(td / "s.asm"),
                 "--force-check-failure"],
                capture_output=True, text=True)
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            data = json.loads((td / "s.json").read_text())
            self.assertFalse(data["checks"]["forced_failure"])
            self.assertTrue(data["checks"]["code_sha256"])


if __name__ == "__main__":
    unittest.main()
