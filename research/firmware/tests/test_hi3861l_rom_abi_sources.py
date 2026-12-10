"""Tests for the pinned ROM/SDK ABI source matrix."""
import json
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

FW = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FW))
import hi3861l_rom_abi_sources as ra  # noqa: E402


class RomAbiSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = ra.build_matrix()

    def test_pinned_source_manifest_and_hashes(self):
        self.assertEqual(self.m["source"]["commit"], ra.PINNED_COMMIT)
        self.assertEqual(self.m["source"]["tag"], ra.PINNED_TAG)
        self.assertTrue(self.m["checks"]["source_manifest_commit"])
        self.assertTrue(self.m["checks"]["source_manifest_hashes"])

    def test_extendfunc_layout(self):
        f = self.m["source_facts"]["extendfunc"]["fields"]
        self.assertEqual({k: v["offset"] for k, v in f.items()},
                         {"int_stat": 0x0, "msg_stat": 0x4, "xfer_count": 0x8,
                          "credit_info": 0xC, "credit_isvalid": 0x10,
                          "comm_reg": 0x11, "commreg_isvalid": 0x51,
                          "valid_commreg_cnt": 0x54})
        self.assertEqual(self.m["source_facts"]["extendfunc"]["size"], 0x58)

    def test_callback_struct_order_and_arity(self):
        self.assertEqual([x["name"] for x in self.m["source_facts"]["callbacks"]],
                         ["rdstart_callback", "rdover_callback", "rderr_callback",
                          "wrstart_callback", "wrover_callback", "processmsg_callback",
                          "soft_rst_callback"])
        self.assertEqual([x["arity"] for x in self.m["source_facts"]["callbacks"]],
                         [2, 0, 0, 2, 0, 1, 0])
        self.assertTrue(self.m["checks"]["callback_struct_match"])
        self.assertTrue(self.m["checks"]["callback_bindings_count"])

    def test_sdio_registers(self):
        r = self.m["source_facts"]["registers"]
        self.assertEqual(r["HI_SDIO_BASE_ADDR"], 0x40340000)
        self.assertEqual(r["SDIO_FUN1_CREDIT_INFO_BASE"], 0x13C)
        self.assertEqual(r["SDIO_FUN1_EXTEND_REG_BASE"], 0x140)
        self.assertTrue(self.m["checks"]["register_constants_match"])

    def test_prototype_arity(self):
        p = {k: v["arity"] for k, v in self.m["source_facts"]["prototypes"].items()}
        self.assertEqual(p["hi_sdio_register_callback"], 1)
        self.assertEqual(p["hi_sdio_write_extendinfo"], 1)
        self.assertEqual(p["hi_sdio_set_admatable"], 4)
        self.assertEqual(p["hi_sdio_complete_send"], 2)
        self.assertEqual(p["hi_sdio_set_pad_admatab"], 3)
        self.assertEqual(p["hi_sdio_send_data"], 1)
        self.assertEqual(p["hi_sdio_get_extend_info"], 0)
        self.assertTrue(self.m["checks"]["prototype_arity_match"])

    def test_write_extendinfo_body_match(self):
        self.assertTrue(self.m["checks"]["write_extendinfo_body_match"])
        self.assertIn("0x490e20", self.m["candidates"][6]["address"])
        self.assertEqual(self.m["candidates"][6]["status"], "strong-body-match")
        self.assertIn(0x54, self.m["target_facts"]["write_extendinfo"]["memory_offsets"])
        self.assertIn(0x13C, self.m["target_facts"]["write_extendinfo"]["memory_offsets"])
        self.assertIn(0x140, self.m["target_facts"]["write_extendinfo"]["memory_offsets"])

    def test_resources_and_candidates(self):
        self.assertTrue(self.m["checks"]["sdk_globals_present"])
        self.assertEqual(self.m["sdk_globals"]["g_extend_func_info"]["size"], 0x58)
        self.assertEqual(self.m["sdk_globals"]["g_chan_callback"]["size"], 28)
        self.assertEqual(self.m["sdk_globals"]["g_admatable"]["size"], 1048)
        self.assertTrue(self.m["address_map"]["status"] == "missing")
        self.assertEqual(self.m["exclusions"], [])
        self.assertTrue(any(x["api"] == "memcpy_s" and x["status"] == "candidate"
                            for x in self.m["candidates"]))

    def test_version_comparison_is_consistent(self):
        self.assertTrue(self.m["checks"]["version_comparison_consistent"])
        self.assertEqual([x["tag"] for x in self.m["version_comparison"]],
                         ["OpenHarmony-v3.2-Beta1", "OpenHarmony-v3.2-Release",
                          "OpenHarmony-v5.0.0-Release"])

    def test_target_body_mutation_breaks_body_match(self):
        code = bytearray(ra.CODE.read_bytes())
        o = ra.sc.off(0x490E5A)
        code[o:o + 2] = bytes.fromhex("1cd7")  # 0x30 -> 0x28
        m = ra.build_matrix(bytes(code), allow_mutated_target=True)
        self.assertFalse(m["checks"]["write_extendinfo_body_match"])

    def test_wrong_manifest_commit_rejected(self):
        with tempfile.TemporaryDirectory(prefix="abi-src-") as td:
            td = Path(td)
            shutil.copytree(ra.SRC, td / "src")
            p = td / "src/source_manifest.json"
            j = json.loads(p.read_text())
            j["source"]["commit"] = "0" * 40
            p.write_text(json.dumps(j))
            with self.assertRaises(ValueError):
                ra.source_facts(td / "src")

    def test_wrong_field_order_rejected(self):
        text = (ra.SRC / "include/hi_sdio_device.h").read_text()
        body = ra.parse_struct(text, "hi_sdio_extendfunc")
        swapped = body.replace("hi_u32                   xfer_count;", "TMP")
        swapped = swapped.replace("hi_u32                   credit_info;", "hi_u32                   xfer_count;")
        swapped = swapped.replace("TMP", "hi_u32                   credit_info;")
        fields = ra.layout_fields(ra.parse_simple_fields(swapped, ra.parse_defines(text)))
        self.assertNotEqual(fields["fields"]["xfer_count"]["offset"], 0x8)
        self.assertNotEqual(fields["fields"]["credit_info"]["offset"], 0xC)

    def test_wrong_abi_arity_rejected(self):
        text = (ra.SRC / "include/hi_sdio_device.h").read_text()
        mutated = text.replace(
            "hi_u32 hi_sdio_set_admatable(hi_u8 *admatable, hi_u32 adma_index, const hi_u32 *data_addr, hi_u32 data_len);",
            "hi_u32 hi_sdio_set_admatable(hi_u8 *admatable, hi_u32 adma_index, hi_u32 data_len);")
        protos = ra.parse_prototypes(mutated)
        self.assertEqual(protos["hi_sdio_set_admatable"]["arity"], 3)
        self.assertNotEqual(protos["hi_sdio_set_admatable"]["arity"], 4)

    def test_missing_symbol_rejected(self):
        obj = ra.parse_elf32((ra.SRC / "objects/libbsp_base.o").read_bytes())
        with self.assertRaises(ValueError):
            ra.section_for_symbol(obj, "hi_sdio_symbol_that_does_not_exist")

    def test_wrong_candidate_map_rejected(self):
        with self.assertRaises(ValueError):
            ra.validate_candidate_map({"0x3f29de": "hi_sdio_set_admatable"},
                                      {"0x3f29de": "hi_sdio_register_callback"})

    def test_sdk_copy_relocation_and_argument_setup(self):
        sdk = self.m["sdk_functions"]["hi_sdio_write_extendinfo"]
        self.assertTrue(any(x["offset"] == 0x28 and x["sym_name"] == "memcpy_s" for x in sdk["relocs"]))
        before = [x["text"] for x in sdk["instruction_evidence"] if x["offset"] < 0x28]
        self.assertIn("addi a3, zero, 0x58", before)
        self.assertIn("addi a1, zero, 0x58", before)
        self.assertFalse(any(x.split(" ", 1)[-1].startswith("a4,") for x in before))
        self.assertEqual(self.m["copy_abi_review"]["sdk_explicit_registers"], ["a0", "a1", "a2", "a3"])

    def test_changed_count_limit_fails_body_anchor(self):
        code = bytearray(ra.CODE.read_bytes())
        o = ra.sc.off(0x490E28)
        code[o:o+4] = bytes.fromhex("13070002")  # 64 -> 32, offsets stay identical
        m = ra.build_matrix(bytes(code), allow_mutated_target=True)
        self.assertFalse(m["checks"]["write_extendinfo_body_match"])

    def test_sdk_relocation_mutation_fails_body_match(self):
        original = ra.sdk_function
        def changed(*args, **kwargs):
            result = original(*args, **kwargs)
            if result["symbol"] == "hi_sdio_write_extendinfo":
                for r in result["relocs"]:
                    if r["sym_name"] == "memcpy_s": r["sym_name"] = "unrelated"
            return result
        with patch.object(ra, "sdk_function", changed):
            m = ra.build_matrix()
        self.assertFalse(m["checks"]["sdk_write_relocations_match"])
        self.assertFalse(m["checks"]["write_extendinfo_body_match"])

    def test_empty_manifest_inventory_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            dst = Path(td)/"src"
            shutil.copytree(ra.SRC, dst)
            p = dst/"source_manifest.json"
            m = json.loads(p.read_text()); m["files"] = []
            p.write_text(json.dumps(m))
            with self.assertRaises(ValueError): ra.source_facts(dst)

    def test_symbol_value_slices_function(self):
        obj = {"symbols": [{"name": "f", "size": 3, "value": 2, "shndx": 1}],
               "sections": [{}, {"bytes": b"xxABCzz"}]}
        self.assertEqual(ra.section_for_symbol(obj, "f")["bytes"], b"ABC")

    def test_unsupported_field_rejected(self):
        with self.assertRaises(ValueError):
            ra.parse_simple_fields("hi_u32 first; hi_u64 inserted; hi_u32 last;", {})
        self.assertEqual(ra.layout_fields(ra.parse_simple_fields("hi_u8 bytes[64];", {}))["size"], 64)

    def test_callback_table_comes_from_bytes(self):
        import copy
        ev = copy.deepcopy(json.loads(ra.TARGET_EV.read_text()))
        ev["callback_graph"]["tables"][0]["slots"][0]["callback"] = "0xdeadbeef"
        m = ra.build_matrix(target_ev=ev)
        self.assertEqual(m["target_facts"]["callback_slots"][0], "0x48d5b2")

    def test_source_only_evidence_not_target_verified(self):
        anchors = {x["id"]: x for x in self.m["anchors"]}
        self.assertEqual(anchors["A5-admatable"]["status"], "source-only")
        self.assertIn("conditional", anchors["A3-callback-struct"]["status"])


if __name__ == "__main__":
    unittest.main()
