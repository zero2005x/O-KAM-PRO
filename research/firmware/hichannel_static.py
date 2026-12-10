#!/usr/bin/env python3
"""Reproducible ET_REL metadata/relocation extract for hichannel.ko.

Read-only.  Does not execute the module.  Parses readelf output only.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KO = HERE / "rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko"
EXPECTED_SIZE = 110_149
EXPECTED_SHA256 = "49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441"

KEY = [
    "oal_netlink_init", "oal_netlink_deinit",
    "oal_recieve_user_msg", "oal_send_user_msg",
    "__netlink_kernel_create", "netlink_unicast",
    "hcc_tx_data_adapt", "hcc_tx_hcc_hdr_init",
    "hcc_host_proc_tx_queue", "hcc_send_descr_control_data",
    "oal_sdio_transfer_list", "oal_sdio_send_msg",
    "hcc_adapt_rx_data_process", "hcc_transfer_rx_data_handler",
]


def run(*args: str) -> str:
    return subprocess.check_output(args, text=True, errors="replace")


def parse_sections(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        m = re.match(r"\s*\[\s*(\d+)\]\s+(\S+)\s+(\S+)\s+([0-9a-f]+)\s+([0-9a-f]+)\s+([0-9a-f]+)", line)
        if m:
            out.append({"index": int(m.group(1)), "name": m.group(2),
                        "type": m.group(3), "addr": m.group(4),
                        "off": m.group(5), "size": m.group(6)})
    return out


def parse_symbols(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        m = re.match(r"\s*\d+:\s+([0-9a-f]{8})\s+(\d+)\s+(\S+)\s+\S+\s+\S+\s+(\S+)\s+(.+)", line)
        if m:
            out.append({"value": int(m.group(1), 16), "size": int(m.group(2)),
                        "type": m.group(3), "ndx": m.group(4),
                        "name": m.group(5).strip()})
    return out


def parse_relocs(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        m = re.match(r"([0-9a-f]{8})\s+([0-9a-f]{8})\s+(\S+)\s+([0-9a-f]{8})\s+(\S+)", line)
        if m:
            out.append({"offset": int(m.group(1), 16), "info": m.group(2),
                        "type": m.group(3), "sym_value": int(m.group(4), 16),
                        "symbol": m.group(5)})
    return out


def main() -> int:
    if not KO.is_file():
        print(f"missing {KO}", file=sys.stderr)
        return 2
    blob = KO.read_bytes()
    digest = hashlib.sha256(blob).hexdigest()
    ok = len(blob) == EXPECTED_SIZE and digest == EXPECTED_SHA256

    eh = run("readelf", "-hW", str(KO))
    sec = parse_sections(run("readelf", "-SW", str(KO)))
    sym = parse_symbols(run("readelf", "-sW", str(KO)))
    rel = parse_relocs(run("readelf", "-rW", str(KO)))

    key_syms = [s for s in sym if s["name"] in KEY]
    key_rel = [r for r in rel if r["symbol"] in KEY]
    data_sec = next((x for x in sec if x["name"] == ".data"), None)
    cfg_input = None
    if data_sec:
        base = int(data_sec["off"], 16)
        cfg_input = int.from_bytes(blob[base + 0xF8:base + 0xFC], "little")
    result = {
        "path": str(KO),
        "size": len(blob),
        "sha256": digest,
        "identity_ok": ok,
        "expected": {"size": EXPECTED_SIZE, "sha256": EXPECTED_SHA256},
        "elf_type": "ET_REL" if "REL (Relocatable" in eh else "unknown",
        "sections": sec,
        "key_symbols": key_syms,
        "key_relocations": key_rel,
        "netlink_cfg_input": f"0x{cfg_input:08x}" if cfg_input is not None else None,
        "netlink_cfg_input_is_oal_recieve_user_msg": cfg_input == 0x1480,
        "limitations": [
            "ET_REL section offsets, not runtime virtual addresses",
            "readelf metadata only; no instruction semantics in this script",
        ],
    }
    out = HERE / "hichannel_static.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"identity_ok={ok} size={len(blob)} sha256={digest}")
    print(f"sections={len(sec)} symbols={len(sym)} relocations={len(rel)}")
    print(f"key symbols={len(key_syms)} key relocations={len(key_rel)}")
    print(f"json={out}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
