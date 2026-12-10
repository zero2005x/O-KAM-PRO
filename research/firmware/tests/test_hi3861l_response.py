#!/usr/bin/env python3
"""Regression tests for the Hi3861L dispatcher/response evidence.

Run from the repository root:
    python3 -m unittest discover -s research/firmware/tests -v
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
FW = HERE.parent
ROOT = FW.parent.parent
sys.path.insert(0, str(FW))

import hi3861l_isa as isa  # noqa: E402
import hi3861l_dispatcher as disp  # noqa: E402
import hi3861l_response as resp  # noqa: E402

CODE = FW / "analysis/hi3861_code.bin"
ENCODER = FW / "rootfs_extract/usr/bin/encoder"
CODE_SHA = "e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7"


class IsaTests(unittest.TestCase):
    def test_self_test(self):
        checks = isa.self_test()
        self.assertTrue(all(checks.values()), checks)

    def test_lli_fields(self):
        code = CODE.read_bytes()
        samples = {
            0xEA68: ("a0", 0x493320),
            0xEA76: ("a7", 0x493320),
            0xEA98: ("a3", 0x493064),
            0xEAA2: ("a0", 0x4931AC),
        }
        for off, (rd, imm) in samples.items():
            got = isa.lli_decode(code, off)
            self.assertIsNotNone(got, hex(off))
            self.assertEqual(got["rd_name"], rd)
            self.assertEqual(got["imm"], imm)
            self.assertEqual(got["length"], 6)

    def test_c_lbu(self):
        got = isa.custom16_decode(0x2100)
        self.assertEqual(got["mnemonic"], "c.lbu")
        self.assertEqual(got["rd_name"], "s0")
        self.assertEqual(got["rs1_name"], "a0")
        self.assertEqual(got["uimm"], 0)


class DispatcherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = CODE.read_bytes()
        cls.enc = ENCODER.read_bytes()
        cls.names = disp.host_names(cls.enc)
        cls.table = disp.parse_table(cls.code, cls.names)
        cls.d = disp.dispatcher_analysis(cls.code, cls.table, cls.names)

    def test_table_geometry(self):
        self.assertEqual(len(self.table), 62)
        self.assertEqual(disp.TABLE_FLASH, 0x4A0930)
        self.assertEqual(disp.TABLE_RAM, 0xDFE90)
        self.assertEqual(disp.TABLE_END_FLASH, 0x4A0C18)
        self.assertTrue(all(e["index_field"] == e["index"] for e in self.table))

    def test_entry24(self):
        e = self.table[24]
        self.assertEqual(e["name"], "cmd_get_wifi_version")
        self.assertEqual(e["handler_image_offset"], "0xea42")
        self.assertEqual(e["index_field"], 24)

    def test_a0_is_index_not_mcu_id(self):
        self.assertEqual(self.d["handler_call"]["a0_source"], "entry+0 (u8 index field)")
        self.assertEqual(self.d["model_version_entry24"]["a0"], 24)

    def test_null_handlers(self):
        nulls = [e["index"] for e in self.table if e["handler_is_null"]]
        self.assertEqual(nulls, [21, 25, 38, 39, 40, 43, 61])

    def test_index38(self):
        x = self.d["index38"]
        self.assertEqual(x["first_difference"]["offset"], 8)
        self.assertFalse(x["prefix_equal"])
        self.assertEqual(x["host_name_lookup"]["path"], "default_null")
        self.assertEqual(x["mcu_name_lookup"]["path"], "null_handler")

    def test_dispatcher_fully_decoded(self):
        self.assertFalse(any(i["unknown"] for i in self.d["instructions"]))
        self.assertEqual(self.d["table_base_instruction"]["imm"], 0xDFE90)
        self.assertEqual(self.d["loop"]["count"], 62)
        self.assertEqual(self.d["loop"]["stride"], 12)

    def test_handler_reference_audit(self):
        a = disp.handler_reference_audit(self.code, self.table)
        for idx in ("24", "20", "31"):
            self.assertEqual(a[idx]["direct_jal_sites"], [])
            self.assertEqual(len(a[idx]["raw_u32_sites"]), 1)
            self.assertEqual(a[idx]["raw_u32_sites"][0], a[idx]["descriptor_handler_field"])

    def test_blocks_have_bytes_and_conditions(self):
        for b in self.d["blocks"]:
            self.assertTrue(b["bytes_hex"])
            self.assertEqual(b["unknown_count"], 0)
            self.assertTrue("branch_condition" in b)

    def test_492000_not_used_as_command_table(self):
        t = disp.table_492000(self.code)
        self.assertEqual(t["count"], 67)
        self.assertEqual(t["direct_absolute_references"], [])
        self.assertNotEqual(self.d["table_base_instruction"]["imm"], 0x492000)


class ResponseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = CODE.read_bytes()
        cls.enc = ENCODER.read_bytes()
        cls.names = disp.host_names(cls.enc)
        cls.table = disp.parse_table(cls.code, cls.names)
        cls.v = resp.version_evidence(cls.code, cls.table)
        cls.w = resp.wakeup_evidence(cls.code, cls.table)
        cls.r = resp.reset_evidence(cls.code, cls.table)

    def test_version_payload(self):
        p = self.v["payload"]
        self.assertEqual(p["application_bytes"], [24, 10, 104, 166])
        self.assertEqual(p["application_bytes_hex"], "180a68a6")
        self.assertEqual(p["length"], 4)
        self.assertEqual(self.v["send_call"]["target"], "0x41b900")

    def test_version_lli(self):
        slots = self.v["lli_slots"]
        self.assertEqual(len(slots), 4)
        self.assertEqual([s["bytes"] for s in slots],
                         ["1f0520334900", "9f0820334900", "9f0664304900", "1f05ac314900"])
        self.assertTrue(all(s["target_string"] for s in slots))

    def test_wakeup(self):
        self.assertEqual(self.w["buffer"]["type_byte"], 20)
        self.assertEqual(self.w["buffer"]["length"], 2)
        self.assertEqual(self.w["send_call"]["target"], "0x41b900")

    def test_reset(self):
        self.assertEqual(self.r["buffer"]["type_byte"], 31)
        self.assertEqual(self.r["buffer"]["length"], 2)
        self.assertEqual(self.r["send_call"]["target"], "0x41b900")

    def test_schema_version_constants(self):
        schema = json.loads((FW / "hi3861l_response_schema.json").read_text())
        v = schema["$defs"]["wifi_version"]["properties"]
        self.assertEqual(v["type"]["const"], 24)
        self.assertEqual(v["major"]["const"], 10)
        self.assertEqual(v["minor"]["const"], 104)
        self.assertEqual(v["patch"]["const"], 166)
        self.assertEqual(v["application_hex"]["const"], "180a68a6")


class GateTests(unittest.TestCase):
    def test_scripts_exit_zero_and_force_failure_nonzero(self):
        with tempfile.TemporaryDirectory(prefix="hi3861l-tests-") as td:
            td = Path(td)
            for script, args, out in [
                (FW / "hi3861l_dispatcher.py",
                 ["--json", str(td / "d.json"), "--asm", str(td / "d.asm")], td / "d.json"),
                (FW / "hi3861l_response.py",
                 ["--json", str(td / "r.json"), "--samples", str(td / "s.json"), "--asm", str(td / "r.asm")], td / "r.json"),
            ]:
                p = subprocess.run([sys.executable, str(script), *args],
                                   cwd=str(ROOT), capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                self.assertTrue(out.is_file())
                q = subprocess.run([sys.executable, str(script), *args, "--force-check-failure"],
                                   cwd=str(ROOT), capture_output=True, text=True)
                self.assertNotEqual(q.returncode, 0, "forced failure must be nonzero")

    def test_inputs_unchanged(self):
        self.assertEqual(hashlib.sha256(CODE.read_bytes()).hexdigest(), CODE_SHA)
        self.assertEqual(hashlib.sha256(ENCODER.read_bytes()).hexdigest(),
                         "023518f571e323a16fe5d773e26e09866b4eed43f4fb0c1618d3283582ff57c5")


if __name__ == "__main__":
    unittest.main()
