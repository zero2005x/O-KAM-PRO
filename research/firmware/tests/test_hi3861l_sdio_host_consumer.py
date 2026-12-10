"""Tests for host SDIO extend-block decode and ET_REL/MIPS evidence."""
import json
import sys
import unittest
from pathlib import Path

FW = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FW))
import hi3861l_sdio_host_consumer as h  # noqa: E402


class HostConsumerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ko = h.MODULE.read_bytes()
        cls.ev = h.analyze(cls.ko)
        cls.obj = h.parse_elf32(cls.ko)

    def test_inputs_and_elf(self):
        self.assertTrue(self.ev["checks"]["module_sha256"])
        self.assertTrue(self.ev["checks"]["code_sha256"])
        self.assertTrue(self.ev["checks"]["et_rel_mips"])
        f = self.ev["functions"]["oal_sdio_do_isr"]
        self.assertEqual(f["module_addr"], 0xAFB0)
        self.assertEqual(f["file_offset"], 0x60 + 0xAFB0)

    def test_section_slice_uses_symbol_value(self):
        f = h.function_slice(self.obj, "oal_sdio_do_isr")
        self.assertEqual(f["module_addr"], 0xAFB0)
        self.assertEqual(f["section"]["name"], ".text")
        self.assertEqual(f["bytes"][:4], bytes.fromhex("b8ffbd27"))
        self.assertNotEqual(f["bytes"], f["section"]["data"][:4])

    def test_hi_lo_relocation_pair(self):
        rs = h.relocs_in_function(self.obj, h.function_slice(self.obj, "oal_sdio_do_isr"))
        at = {r["offset"]: r for r in rs}
        self.assertEqual(at[0xB070]["type"], 5)
        self.assertEqual(at[0xB070]["sym_name"], "sdio_memcpy_fromio")
        self.assertEqual(at[0xB078]["type"], 6)
        self.assertEqual(at[0xB078]["sym_name"], "sdio_memcpy_fromio")

    def test_indirect_call_and_delay_slot(self):
        call = h.find_calls(self.obj, "oal_sdio_do_isr", {"sdio_memcpy_fromio"})[0]
        self.assertEqual(call["site"], 0xB07C)
        self.assertEqual(call["args"]["a2"], 0x30)
        self.assertEqual(call["args"]["a3"], 0x50)
        self.assertIn("80", call["delay_slot"])

    def test_credit_read_and_msg_read(self):
        credit = h.find_calls(self.obj, "oal_sdio_get_credit", {"sdio_memcpy_fromio"})[0]
        self.assertEqual((credit["args"]["a2"], credit["args"]["a3"]), (0x3C, 4))
        msg = h.find_calls(self.obj, "oal_sdio_msg_irq", {"sdio_readl"})[0]
        self.assertEqual(msg["args"]["a1"], 0x28)
        write = h.find_calls(self.obj, "oal_sdio_send_msg", {"sdio_writel"})[0]
        self.assertEqual(write["args"]["a2"], 0x24)

    def test_address_translation(self):
        self.assertEqual(h.cpu_from_host(0x3C), 0x13C)
        self.assertEqual(h.cpu_from_host(0x40), 0x140)
        self.assertNotEqual(h.cpu_from_host(0x140), 0x140)
        table = {x["host_offset"]: x["cpu_offset"] for x in self.ev["address_translation"]["table"]}
        self.assertEqual(table[0x3C], 0x13C)
        self.assertEqual(table[0x40], 0x140)
        self.assertEqual(table[0x38], 0x138)

    def test_build_rx_list_anchors(self):
        checks = self.ev["checks"]
        self.assertTrue(checks["build_byte_10"])
        self.assertTrue(checks["build_shift_5"])
        self.assertTrue(checks["build_limit_64"])
        self.assertEqual(self.ev["host_decode"]["anchors"]["build_total_load"], "lw $2, 8($8)")

    def test_n1_n4_n31_n32(self):
        for k, count, total in (("n1", 1, 0x60), ("n4", 4, 0x180),
                                ("n31", 31, 0xC00), ("n32", 32, 0xC00)):
            c = self.ev["decoder_cases"][k]
            self.assertTrue(c["accepts"], k)
            self.assertEqual(c["count"], count)
            self.assertEqual(c["aligned_total"], total)
            self.assertTrue(c["zero_terminated"])

    def test_mixed_aligned_spans(self):
        c = self.ev["decoder_cases"]["mixed"]
        self.assertTrue(c["accepts"])
        self.assertEqual(c["spans"], [0x20, 0x40, 0x60, 0x80])
        self.assertEqual(c["total"], 0x140)
        self.assertEqual(c["aligned_total"], 0x140)

    def test_zero_empty(self):
        c = self.ev["decoder_cases"]["zero"]
        self.assertFalse(c["accepts"])
        self.assertTrue(c["total_matches"])
        self.assertEqual(c["modeled_return"], -22)
        self.assertEqual(c["count"], 0)
        self.assertEqual(c["total"], 0)

    def test_truncated_64(self):
        c = self.ev["decoder_cases"]["truncated64"]
        self.assertEqual(c["count"], 64)
        self.assertTrue(c["truncated_at_limit"])
        self.assertFalse(c["zero_terminated"])

    def test_zero_with_trailing_nonzero_ignored(self):
        regs = bytearray(64)
        regs[0] = 1
        regs[2] = 2
        d = h.decode_comm_reg(bytes(regs), 0x20)
        self.assertTrue(d["accepts"])
        self.assertEqual(d["count"], 1)
        self.assertEqual(d["spans"], [0x20])

    def test_mismatch_rejected(self):
        c = self.ev["decoder_cases"]["mismatch"]
        self.assertFalse(c["accepts"])
        self.assertFalse(c["total_matches"])

    def test_unaligned_raw_spans_not_representable(self):
        raw = self.ev["decoder_cases"]["raw_unaligned"]
        self.assertEqual(raw["encoded"][:8], "00010102")
        self.assertEqual(raw["decoded"]["count"], 0)
        self.assertEqual(raw["decoded"]["spans"], [])
        self.assertTrue(raw["decoded"]["total_matches"])
        self.assertFalse(raw["decoded"]["accepts"])  # empty list returns -22

    def test_hcc_header_and_payload_boundary(self):
        a = h.hcc_header(bytes([0x01, 0x00, 0x00, 0x00]))
        self.assertEqual((a["type"], a["header_len"], a["field12"]), (0, 0x40, 0))
        b = h.hcc_header(bytes([0x01, 0x60, 0x10, 0x01]))
        self.assertEqual((b["type"], b["header_len"], b["field12"]), (0, 0x43, 0x11))
        self.assertEqual(b["candidate_payload_end"], 0x43 + 0x11)

    def test_direct_extend_scan_negative(self):
        self.assertEqual(self.ev["sdio_call_scan"]["direct_extend_hits"], [])
        offsets = [(c["function"], c["target"], c["args"].get("a2"), c["args"].get("a1"))
                   for c in self.ev["sdio_call_scan"]["calls"]]
        self.assertIn(("oal_sdio_do_isr", "sdio_memcpy_fromio", 0x30, None), offsets)
        self.assertNotIn(("oal_sdio_do_isr", "sdio_memcpy_fromio", 0x140, None), offsets)

    def test_mutation_shift_rejected(self):
        code = bytearray(self.ko)
        obj = h.parse_elf32(bytes(code))
        f = h.function_slice(obj, "oal_sdio_build_rx_list")
        off = f["file_offset"] + (0x989C - f["module_addr"])
        code[off:off + 4] = (0x00073940).to_bytes(4, "little")  # sll by 4
        with self.assertRaises(ValueError):
            h.analyze(bytes(code))

    def test_mutation_zero_branch_rejected(self):
        code = bytearray(self.ko)
        obj = h.parse_elf32(bytes(code))
        f = h.function_slice(obj, "oal_sdio_build_rx_list")
        off = f["file_offset"] + (0x98A0 - f["module_addr"])
        code[off:off + 4] = (0).to_bytes(4, "little")
        with self.assertRaises(ValueError):
            h.analyze(bytes(code))

    def test_mutation_total_field_rejected(self):
        code = bytearray(self.ko)
        obj = h.parse_elf32(bytes(code))
        f = h.function_slice(obj, "oal_sdio_build_rx_list")
        off = f["file_offset"] + (0x9944 - f["module_addr"])
        word = int.from_bytes(code[off:off + 4], "little")
        self.assertEqual(word & 0xffff, 8)
        code[off:off + 4] = (word & 0xffff0000 | 0xc).to_bytes(4, "little")
        with self.assertRaises(ValueError):
            h.analyze(bytes(code))

    def test_wrong_relocation_symbol_rejected(self):
        code = bytearray(self.ko)
        obj = h.parse_elf32(bytes(code))
        ro = h.reloc_file_offset(obj, 0xB070)
        self.assertIsNotNone(ro)
        # Replace the symbol index with the empty/undefined symbol 0.
        info = int.from_bytes(code[ro:ro + 4], "little")
        code[ro:ro + 4] = (0 << 8 | (info & 0xff)).to_bytes(4, "little")
        with self.assertRaises(ValueError):
            h.analyze(bytes(code))

    def test_missing_symbol_rejected(self):
        with self.assertRaises(ValueError):
            h.function_slice(self.obj, "symbol_does_not_exist")

    def test_force_check_failure(self):
        with __import__("tempfile").TemporaryDirectory(prefix="host-test-") as td:
            td = Path(td)
            import subprocess
            p = subprocess.run([sys.executable, str(FW / "hi3861l_sdio_host_consumer.py"),
                                "--json", str(td / "h.json"), "--force-check-failure"],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            data = json.loads((td / "h.json").read_text())
            self.assertFalse(data["checks"]["forced_failure"])

    def mutated_word(self, addr, transform):
        b = bytearray(self.ko)
        off = 0x60 + addr
        word = int.from_bytes(b[off:off+4], "little")
        b[off:off+4] = transform(word).to_bytes(4, "little")
        return bytes(b)

    def test_limit_comes_from_instruction_not_constant(self):
        ko = self.mutated_word(0x9884, lambda w: (w & 0xffff0000) | 32)
        ev = h.analyze(ko, allow_mutated_module=True)
        self.assertEqual(ev["host_decode"]["max_entries"], 32)
        self.assertFalse(ev["checks"]["build_limit_64"])
        self.assertFalse(ev["checks"]["reviewed_math_words_match"])

    def test_semantic_mutations_fail_after_hash_bypass(self):
        changes = [
            (0x989c, lambda w: (w & ~(31<<6)) | (4<<6)),
            (0x98a0, lambda w: (w & 0x03ffffff) | (5<<26)),
            (0x9944, lambda w: (w & 0xffff0000) | 12),
            (0x998c, lambda w: (w & 0xffff0000) | 0xfff8),
            (0x9920, lambda w: (w & 0xffff0000) | 0),
        ]
        for addr, change in changes:
            with self.subTest(addr=hex(addr)):
                ev = h.analyze(self.mutated_word(addr, change), allow_mutated_module=True)
                self.assertFalse(ev["checks"]["reviewed_math_words_match"])

    def test_hcc_strip_gate_mutation_fails(self):
        ko = self.mutated_word(0x5e34, lambda w: (w & 0x03ffffff) | (5<<26))
        ev = h.analyze(ko, allow_mutated_module=True)
        self.assertFalse(ev["checks"]["reviewed_hcc_words_match"])

    def test_hcc_short_path_and_oversize_field(self):
        header = bytes([0x10, 0, 0x40, 0])  # type1, header64, payload4
        normal = h.hcc_header(header, 96)
        self.assertTrue(normal["header_stripped"])
        self.assertEqual(normal["effective_start_offset"], 64)
        short = h.hcc_header(header, 32)
        self.assertFalse(short["header_stripped"])
        self.assertEqual(short["effective_start_offset"], 0)
        self.assertEqual(short["type1_sink_length"], 4)
        large = h.hcc_header(bytes([0x10, 0, 0xf0, 0xff]), 96)
        self.assertFalse(large["field_fits_after_header"])
        self.assertEqual(large["type1_sink_length"], 4095)

    def test_call_args_unknown_load_kills_old_literal(self):
        import struct
        # a2=0x140; a2=*(s0); jalr v0; delay a3=0x50
        f = {"module_addr": 0, "bytes": struct.pack("<IIII", 0x24060140, 0x8e060000, 0x0040f809, 0x24070050),
             "section": {"name": ".text"}}
        args = h.call_args(f, {"relocs": []}, 8)
        self.assertIsNone(args["a2"])
        self.assertEqual(args["a3"], 0x50)

    def test_overwritten_call_target_not_resolved(self):
        ko = self.mutated_word(0xb074, lambda w: 0x00001021)  # addu v0,zero,zero
        obj = h.parse_elf32(ko)
        f = h.function_slice(obj, "oal_sdio_do_isr")
        self.assertIsNone(h.resolve_jalr(f, obj, 0xb07c, 2))

    def test_nonzero_call_relocation_addend_not_resolved(self):
        ko = self.mutated_word(0xb078, lambda w: (w & 0xffff0000) | 4)
        obj = h.parse_elf32(ko)
        f = h.function_slice(obj, "oal_sdio_do_isr")
        self.assertIsNone(h.resolve_jalr(f, obj, 0xb07c, 2))

    def test_relocations_are_scoped_to_section(self):
        import copy
        obj = copy.deepcopy(self.obj)
        wrong = dict(h.reloc_at(obj, 0xb070)); wrong["section"] = ".rel.data"; wrong["sym_name"] = "wrong"
        obj["relocs"].insert(0, wrong)
        f = h.function_slice(obj, "oal_sdio_do_isr")
        self.assertEqual(h.resolve_jalr(f, obj, 0xb07c, 2), "sdio_memcpy_fromio")
        self.assertNotIn(wrong, h.relocs_in_function(obj, f))
        self.assertEqual(h.reloc_file_offset(obj, 0xb070), h.reloc_file_offset(self.obj, 0xb070))

    def test_model_limit_and_truncated_input(self):
        for limit in [-1, 0, 65]:
            with self.assertRaises(ValueError): h.decode_comm_reg(bytes(64), 0, limit)
        with self.assertRaises(ValueError): h.decode_comm_reg(bytes(63), 0)
        self.assertEqual(len(h.encode_spans([32]*65)), 64)

    def test_cross_end_mapping_is_candidate(self):
        self.assertIn("candidate", self.ev["address_translation"]["status"])


if __name__ == "__main__":
    unittest.main()
