"""Acceptance regressions for real instruction changes and evidence boundaries."""
import sys
import unittest
from pathlib import Path
FW = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FW))
import hi3861l_isa as isa
import hi3861l_dispatcher as disp
import hi3861l_response as resp
import hi3861l_static as static

class AcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = (FW / "analysis/hi3861_code.bin").read_bytes()
        cls.table = disp.parse_table(cls.code, [])

    def test_push_rcount_does_not_include_sp16_bit(self):
        # Spec fields: sp16=[12:8], rcount=[7:4]. Odd sp16 previously added 16.
        for sp16 in (0, 1, 3, 31):
            for count in (1, 2, 13, 15):
                got = isa.custom16_decode(0x8008 | (sp16 << 8) | (count << 4))
                self.assertEqual(got["rcount"], count)
                self.assertEqual(got["stack_adjust"], 16 * ((count + 3)//4 + sp16))
                self.assertEqual(len(got["regs"]), count)

    def test_reserved_push_is_unknown(self):
        got = isa.custom16_decode(0x8108)
        self.assertTrue(got["unknown"])

    def test_compressed_branch_has_two_successors(self):
        ins = isa.disassemble(self.code, disp.DISPATCHER_ENTRY-disp.BASE,
                              disp.DISPATCHER_END-disp.BASE, disp.BASE)
        blocks = isa.split_basic_blocks(ins, disp.DISPATCHER_ENTRY, disp.DISPATCHER_END)
        b = next(b for b in blocks if b["instructions"][-1] == 0x41C96A)
        self.assertEqual(set(b["successors"]), {0x41C978, 0x41C96C})
        self.assertIn(0x41C978, [b["start"] for b in blocks])

    def test_static_parser_uses_same_geometry(self):
        entries = static.mcu_command_table(self.code)
        self.assertEqual(entries[24]["mcu_index"], 24)
        self.assertEqual(entries[24]["handler_image_offset"], "0xea42")
        self.assertEqual(entries[0]["table_image_offset"], "0x93570")
        self.assertNotIn("mcu_id", entries[24])

    def test_version_store_change_invalidates_derived_payload(self):
        code = bytearray(self.code)
        # sh a5,9(sp) -> sb a5,9(sp), still a valid decoded instruction.
        code[0xEA5D] ^= 0x10
        with self.assertRaises(ValueError):
            resp.version_evidence(bytes(code), self.table)

    def test_wakeup_length_change_is_rejected(self):
        code = bytearray(self.code)
        off=0x41BD08-disp.BASE
        code[off:off+2] = bytes.fromhex("8d45") # c.li a1,3
        with self.assertRaises(ValueError):
            resp.wakeup_evidence(bytes(code), self.table)

    def test_dispatcher_index_offset_change_is_rejected(self):
        code = bytearray(self.code)
        off=0x41CA12-disp.BASE
        code[off+2] ^= 0x40 # offset 0 -> 4; valid lbu, wrong field
        with self.assertRaises(ValueError):
            disp.dispatcher_analysis(bytes(code), self.table, [])

    def test_object_pointer_is_not_prefix_evidence(self):
        data = resp.send_downstream(self.code)
        self.assertIn("pointer", data["offset_0x54_note"])
        self.assertNotIn("establishes an internal prefix", data["offset_0x54_note"])

if __name__ == "__main__":
    unittest.main()
