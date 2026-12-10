#!/usr/bin/env python3
"""Package and verify complete BMW1 open firmware images (T31Z mtd3 + Hi3861L type=99).

Outputs under firmware/dist/:
  1. bmw1_t31z_rootfs_mtd3.img         Raw mtd3 lzop rootfs (for SD flashcp / upgrade.sh)
  2. bmw1_t31z_ota_mtd3.bin            Stage-2 type=3 OTA container (auto_download_file.cgi)
  3. bmw1_hi3861l_type99.bin           Raw Stage-3 Hi3861L type=99 (okam-fw --ota-3861l)
  4. bmw1_hi3861l_ota_type99.bin       Single-partition type=99 OTA container
  5. bmw1_full_ota_mtd3_and_3861l.bin  Combined type=3 + type=99 OTA container
  6. bmw1_stock_restore_mtd3.img       Unmodified stock mtd3 image (SD rollback)
  7. bmw1_stock_restore_ota.bin        Unmodified stock type=3 OTA container
  8. MANIFEST.json                     SHA-256 checksums, sizes, and gate results
"""
from __future__ import annotations

import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "research/firmware"))
sys.path.insert(0, str(REPO / "firmware/hi3861l"))

import cpio_patch
import ota_container
import rootfs_pack
import build_hi3861l

STOCK_CPIO = REPO / "research/firmware/rootfs_decomp.bin"
T31Z_BIN = REPO / "firmware/t31z/build/okam-fw"
T31Z_RCS = REPO / "firmware/t31z/rootfs_overlay/etc/init.d/rcS"
HI3861L_BIN = REPO / "firmware/hi3861l/build/bmw1_hi3861l_type99.bin"
DIST_DIR = REPO / "firmware/dist"

MTD3_LIMIT = 4 * 1024 * 1024
OTA_VERSION = "48.101.170.15"   # 3rd octet 170 required by UpgradeVersionCheck
ROOTFS_FLASH_OFF = 0x360000
HI3861L_FLASH_OFF = 0x1000000


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def build_ota_container(version: str, partitions: list[tuple[int, int, bytes, bool]]) -> bytes:
    """Build a BMW1 OTA container (`brushFlash.c` format).

    Each item in `partitions` is (ptype, flash_off, raw_data, is_rootfs_lzop).
    """
    out = bytearray()
    out += ota_container.MAGIC                       # +0x00: 11 22 33 44
    out += struct.pack("<I", 4)                      # +0x04: header version 4
    out += version.encode()[:16].ljust(16, b"\x00")  # +0x08: version string
    out += b"\x00" * (0x28 - len(out))               # pad to +0x28

    for ptype, flash_off, data, is_rootfs_lzop in partitions:
        if is_rootfs_lzop:
            part = ota_container.build_partition(data, ptype, flash_off)
        else:
            # type=99 in stock firmware is NOT 4096-padded; exact length + CRC32
            crc = zlib.crc32(data) & 0xFFFFFFFF
            part = struct.pack("<IIII", ptype, flash_off, len(data), crc) + data
        out += part
    return bytes(out)


def verify_ota(blob: bytes, expected_types: list[int]) -> list[dict]:
    assert blob[:4] == ota_container.MAGIC
    parts = ota_container.parse_container(blob, start=0x28)
    assert [p["type"] for p in parts] == expected_types, f"types {[p['type'] for p in parts]} != {expected_types}"
    for p in parts:
        assert p["ok"], f"CRC mismatch on partition type={p['type']}"
    end = parts[-1]["data_at"] + parts[-1]["size"]
    assert end == len(blob), f"trailing bytes in OTA container: end={end} len={len(blob)}"
    return parts


def verify_no_vendor_cloud(binary: bytes, label: str) -> None:
    low = binary.lower()
    for bad in (b"eye4", b"aliyun", b"veepai", b"vstarcam", b"vsscloud", b"tuya"):
        if bad in low:
            raise RuntimeError(f"Forbidden vendor string {bad!r} found in {label}")


def main() -> int:
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    assert STOCK_CPIO.exists(), f"Missing {STOCK_CPIO}"
    assert T31Z_BIN.exists(), f"Missing {T31Z_BIN} (run make in firmware/t31z first)"
    assert HI3861L_BIN.exists(), f"Missing {HI3861L_BIN} (run build_hi3861l.py first)"

    # Gate 1: Verify cpio_patch reproduces stock cpio byte-for-byte
    stock_cpio_bytes = STOCK_CPIO.read_bytes()
    stock_entries = cpio_patch.parse(stock_cpio_bytes)
    assert cpio_patch.build(stock_entries, verbatim=True) == stock_cpio_bytes, "Gate 1 FAILED: stock cpio round-trip mismatch"
    print(f"[Gate 1] PASS: stock cpio ({len(stock_entries)} entries, {len(stock_cpio_bytes):,} B) byte-identical round-trip")

    # Build unmodified stock restore mtd3 image & OTA container
    stock_mtd3 = rootfs_pack.build_stream(stock_cpio_bytes)
    ok_s, det_s = rootfs_pack.verify(stock_mtd3, stock_cpio_bytes)
    assert ok_s, f"stock restore lzop verify failed: {det_s}"
    assert len(stock_mtd3) <= MTD3_LIMIT
    stock_ota = build_ota_container(OTA_VERSION, [(3, ROOTFS_FLASH_OFF, stock_mtd3, True)])
    verify_ota(stock_ota, [3])

    # Build patched open T31Z rootfs cpio:
    # - Remove stock vendor 5.2 MB usr/bin/encoder (eliminating Eye4/Aliyun/P2P bloat)
    # - Replace etc/init.d/rcS (strictly Unix LF line endings, mode 0100755)
    # - Add stripped static usr/bin/okam-fw (mode 0100755)
    okam_fw_bytes = T31Z_BIN.read_bytes()
    verify_no_vendor_cloud(okam_fw_bytes, "okam-fw")

    rcs_bytes = T31Z_RCS.read_bytes().replace(b"\r\n", b"\n")
    assert b"\r" not in rcs_bytes, "CRLF detected in rcS!"

    entries = cpio_patch.parse(stock_cpio_bytes)
    removed_encoder = False
    new_entries = []
    for e in entries:
        if e.name in ("usr/bin/encoder", "./usr/bin/encoder"):
            removed_encoder = True
            print(f"  removed {e.name!r} ({e.fields['filesize']:,} B)")
            continue
        if e.name in ("etc/init.d/rcS", "./etc/init.d/rcS"):
            print(f"  replaced {e.name!r}: {e.fields['filesize']:,} -> {len(rcs_bytes):,} B")
            e.data = rcs_bytes
            e.fields["filesize"] = len(rcs_bytes)
            e.fields["mode"] = 0o100755
            e.raw_header = None
        new_entries.append(e)
    assert removed_encoder, "usr/bin/encoder not found in stock rootfs cpio!"

    trailer_i = next(i for i, e in enumerate(new_entries) if e.name == cpio_patch.TRAILER)
    max_ino = max(e.fields["ino"] for e in new_entries)
    ref_mtime = new_entries[trailer_i - 1].fields["mtime"]
    fw_entry = cpio_patch.Entry(
        "usr/bin/okam-fw",
        {
            "ino": max_ino + 1,
            "mode": 0o100755,
            "uid": 0,
            "gid": 0,
            "nlink": 1,
            "mtime": ref_mtime,
            "filesize": len(okam_fw_bytes),
            "devmajor": 0,
            "devminor": 0,
            "rdevmajor": 0,
            "rdevminor": 0,
            "namesize": len("usr/bin/okam-fw") + 1,
            "check": 0,
        },
        okam_fw_bytes,
        None,
    )
    new_entries.insert(trailer_i, fw_entry)
    print(f"  added 'usr/bin/okam-fw' ({len(okam_fw_bytes):,} B, mode 0100755)")

    open_cpio = cpio_patch.build(new_entries, verbatim=True)
    # Re-parse patched cpio and assert integrity
    reparsed = cpio_patch.parse(open_cpio)
    names = {e.name for e in reparsed}
    assert "usr/bin/okam-fw" in names
    assert "usr/bin/encoder" not in names and "./usr/bin/encoder" not in names
    rcs_check = next(e for e in reparsed if e.name in ("etc/init.d/rcS", "./etc/init.d/rcS"))
    assert rcs_check.data == rcs_bytes and (rcs_check.mode & 0o777) == 0o755
    fw_check = next(e for e in reparsed if e.name == "usr/bin/okam-fw")
    assert fw_check.data == okam_fw_bytes and (fw_check.mode & 0o777) == 0o755
    print(f"[Gate 2] PASS: patched cpio ({len(reparsed)} entries, {len(open_cpio):,} B) re-parsed cleanly")

    # Gate 3: Vendor lzop stream pack + round-trip decompress check + mtd3 size budget
    open_mtd3 = rootfs_pack.build_stream(open_cpio)
    ok_o, det_o = rootfs_pack.verify(open_mtd3, open_cpio)
    assert ok_o, f"Gate 3 FAILED: open rootfs lzop verify failed: {det_o}"
    assert len(open_mtd3) <= MTD3_LIMIT, f"Gate 3 FAILED: {len(open_mtd3)} > {MTD3_LIMIT}"
    headroom = MTD3_LIMIT - len(open_mtd3)
    print(f"[Gate 3] PASS: mtd3 lzop image {len(open_mtd3):,} B (headroom {headroom:,} B / {headroom/1024/1024:.2f} MiB) — {det_o}")

    # Gate 4: Re-verify Hi3861L type=99 container (4x SHA-256, LZMA 6e00000100, HNV$, ROM map)
    t99_bytes = HI3861L_BIN.read_bytes()
    stock_hnv = build_hi3861l.extract_stock_hnv()
    hi_info = build_hi3861l.verify_hi3861l_container(t99_bytes, stock_hnv)
    build_hi3861l.verify_rom_map()
    build_hi3861l.verify_no_cloud_strings()
    print(f"[Gate 4] PASS: Hi3861L type=99 ({len(t99_bytes):,} B, 13/13 ROM, 4x SHA-256, BMW1 HNV$ preserved)")

    # Gate 5: Build and verify all OTA containers
    t31z_ota = build_ota_container(OTA_VERSION, [(3, ROOTFS_FLASH_OFF, open_mtd3, True)])
    p_t31z = verify_ota(t31z_ota, [3])

    hi_ota = build_ota_container(OTA_VERSION, [(99, HI3861L_FLASH_OFF, t99_bytes, False)])
    p_hi = verify_ota(hi_ota, [99])

    full_ota = build_ota_container(
        OTA_VERSION,
        [
            (3, ROOTFS_FLASH_OFF, open_mtd3, True),
            (99, HI3861L_FLASH_OFF, t99_bytes, False),
        ],
    )
    p_full = verify_ota(full_ota, [3, 99])
    print("[Gate 5] PASS: all OTA containers parsed back with valid CRC32s and zero trailing bytes")

    artifacts = {
        "bmw1_t31z_rootfs_mtd3.img": open_mtd3,
        "bmw1_t31z_ota_mtd3.bin": t31z_ota,
        "bmw1_hi3861l_type99.bin": t99_bytes,
        "bmw1_hi3861l_ota_type99.bin": hi_ota,
        "bmw1_full_ota_mtd3_and_3861l.bin": full_ota,
        "bmw1_stock_restore_mtd3.img": stock_mtd3,
        "bmw1_stock_restore_ota.bin": stock_ota,
    }

    manifest = {
        "target": "O-KAM Pro / BMW1 (Ingenic T31Z + HiSilicon Hi3861LV100)",
        "ota_version_header": OTA_VERSION,
        "hi3861l_firmware_version": "20.0.1",
        "mtd3_limit_bytes": MTD3_LIMIT,
        "mtd3_open_bytes": len(open_mtd3),
        "mtd3_headroom_bytes": headroom,
        "hi3861l_verification": hi_info,
        "gates": {
            "gate1_stock_cpio_roundtrip": "PASS",
            "gate2_open_cpio_reparse": "PASS",
            "gate3_mtd3_lzop_roundtrip_and_size": "PASS",
            "gate4_hi3861l_rom_hnv_4x_sha256_nocloud": "PASS",
            "gate5_ota_containers_crc32": "PASS",
        },
        "files": {},
    }

    for name, blob in artifacts.items():
        path = DIST_DIR / name
        path.write_bytes(blob)
        manifest["files"][name] = {
            "size": len(blob),
            "sha256": sha256_bytes(blob),
        }

    (DIST_DIR / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"\nWrote {len(artifacts)} verified firmware images + MANIFEST.json to {DIST_DIR}")
    for name, meta in manifest["files"].items():
        print(f"  {name:36s} {meta['size']:>10,} B  sha256={meta['sha256'][:16]}...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
