#!/usr/bin/env python3
"""Build and package BMW1 Hi3861L open firmware (type=99 OTA image).

Preserves BMW1's exact factory 0x1000-byte HNV$ RF calibration NV blob from
research/firmware/firmware_48.101.170.15.bin, compresses using Huawei's
lzma_tool (exact lc=2, lp=1, pb=2, dict=64KiB format required by Hi3861L
flashboot), computes all 4 SHA-256 digests (sign_alg=0x3f), and verifies:
  1. 13/13 Mask ROM & RAM addresses match BMW1 silicon byte-for-byte
  2. All 4 SHA-256 hashes (outer header, outer inner, nested header, nested inner)
  3. LZMA round-trip decompression
  4. section1 == BMW1 factory HNV$ byte-for-byte
  5. Zero Eye4 / Aliyun / vendor cloud strings in final ELF
"""
from __future__ import annotations

import hashlib
import lzma
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
STOCK_FW = REPO / "research/firmware/firmware_48.101.170.15.bin"
APP_SRC = REPO / "firmware/hi3861l/app/okam_doorbell"
OUT_DIR = REPO / "firmware/hi3861l/build"
SDK_DIR = Path("/home/kali/.cache/okam-toolchains/Hi3861LV100/Hi3861LV100R001C00SPC012B080")
TOOLCHAIN_BIN = Path("/home/kali/.cache/okam-toolchains/hcc_riscv32/bin")
SCONS_BIN = Path("/home/kali/.cache/okam-toolchains/venv-scons/bin")

STOCK_T99_OFFSET = 0x6F2068
STOCK_T99_SIZE = 378_080

EXPECTED_ROM_SYMS = {
    "__rom_text_begin__": 0x3B8000,
    "hi_sdio_register_callback": 0x3F29DE,
    "hi_sdio_send_data": 0x3F2AF0,
    "hi_sdio_set_admatable": 0x3F2B5E,
    "hi_sdio_complete_send": 0x3F2B86,
    "hi_sdio_set_pad_admatab": 0x3F2B9C,
    "hi_sdio_get_extend_info": 0x3F3032,
    "memcpy_s": 0x3FB822,
    "memset_s": 0x3FB8E0,
    "__rom_bss_begin__": 0x11A9C0,
    "g_extend_func_info": 0x11B5A0,
    "g_sdio_info": 0x11B800,
    "__rom_data1_begin__": 0x11D7E0,
}


def extract_stock_hnv() -> bytes:
    raw = STOCK_FW.read_bytes()
    t99 = raw[STOCK_T99_OFFSET : STOCK_T99_OFFSET + STOCK_T99_SIZE]
    nested = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(t99[0x3C0:])
    sec1_off = struct.unpack_from("<I", nested, 0x2B8)[0]
    sec1_len = struct.unpack_from("<I", nested, 0x2BC)[0]
    hnv = nested[sec1_off : sec1_off + sec1_len]
    assert sec1_len == 0x1000 and hnv.startswith(b"HNV$"), f"unexpected stock HNV$: off={sec1_off:#x} len={sec1_len:#x}"
    return hnv


def build_sdk_app() -> None:
    dst = SDK_DIR / "app/okam_doorbell"
    if dst.is_symlink():
        dst.unlink()
    elif dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(APP_SRC, dst)

    cfg_path = SDK_DIR / "build/config/usr_config.mk"
    cfg = cfg_path.read_text()
    cfg = cfg.replace("# CONFIG_SDIO_SUPPORT is not set", "CONFIG_SDIO_SUPPORT=y")
    cfg = cfg.replace("CONFIG_AT_SUPPORT=y", "# CONFIG_AT_SUPPORT is not set")
    cfg = cfg.replace("CONFIG_IPERF=y", "# CONFIG_IPERF is not set")
    cfg_path.write_text(cfg)

    env = os.environ.copy()
    env["PATH"] = f"{TOOLCHAIN_BIN}:{SCONS_BIN}:{env['PATH']}"
    subprocess.run(
        ["scons", "-Q", "-j4", "app=okam_doorbell"],
        cwd=SDK_DIR,
        env=env,
        check=True,
    )


def verify_rom_map() -> None:
    map_txt = (SDK_DIR / "output/bin/Hi3861L_okam_doorbell.map").read_text()
    for sym, exp in EXPECTED_ROM_SYMS.items():
        m = re.search(rf"0x([0-9a-fA-F]+)\s+{re.escape(sym)}\b", map_txt)
        got = int(m.group(1), 16) if m else None
        if got != exp:
            raise RuntimeError(f"ROM/RAM mismatch for {sym}: got={got} exp={exp:#x}")
    if "libokam_doorbell.a(okam_hcc_sdio.o)" not in map_txt:
        raise RuntimeError("okam_hcc_sdio.o not linked!")


def verify_no_cloud_strings() -> None:
    elf = (SDK_DIR / "output/bin/Hi3861L_okam_doorbell.out").read_bytes().lower()
    for bad in (b"eye4", b"aliyun", b"veepai", b"vstarcam", b"vsscloud", b"tuya", b"hilink"):
        if bad in elf:
            raise RuntimeError(f"Forbidden vendor string found in Hi3861L ELF: {bad!r}")


def recompute_hi3861l_hashes(buf: bytearray) -> None:
    # Inner section hash at 0x2c0..0x2e0 = SHA256(buf[0x280:0x2c0] + buf[0x3c0:])
    inner_hash = hashlib.sha256(bytes(buf[0x280:0x2C0]) + bytes(buf[0x3C0:])).digest()
    buf[0x2C0:0x2E0] = inner_hash
    # Outer common header hash at 0x180..0x1a0 = SHA256(buf[0x000:0x180])
    outer_hash = hashlib.sha256(bytes(buf[0x000:0x180])).digest()
    buf[0x180:0x1A0] = outer_hash


def verify_hi3861l_container(data: bytes, expected_hnv: bytes) -> dict:
    assert struct.unpack_from("<I", data, 0x000)[0] == 0x3C78961E
    assert data[0x10:0x18] == b"Hi3861L\x00"
    assert struct.unpack_from("<I", data, 0x030)[0] == 0x444200F0
    assert struct.unpack_from("<I", data, 0x034)[0] == len(data)
    assert struct.unpack_from("<I", data, 0x03C)[0] == 0x003F0000

    # Verify outer header hash & outer inner hash
    exp_outer = hashlib.sha256(data[0x000:0x180]).digest()
    assert data[0x180:0x1A0] == exp_outer, "outer header SHA-256 mismatch"
    exp_outer_inner = hashlib.sha256(data[0x280:0x2C0] + data[0x3C0:]).digest()
    assert data[0x2C0:0x2E0] == exp_outer_inner, "outer inner SHA-256 mismatch"

    # Verify LZMA properties match Hi3861L flashboot (6e 00 00 01 00)
    assert data[0x3C0:0x3C5] == bytes.fromhex("6e00000100"), f"unexpected LZMA props: {data[0x3C0:0x3C5].hex()}"

    # Decompress nested container
    comp_len = struct.unpack_from("<I", data, 0x2B0)[0]
    nested = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(data[0x3C0 : 0x3C0 + comp_len])
    assert struct.unpack_from("<I", nested, 0x000)[0] == 0x3C78961E
    assert struct.unpack_from("<I", nested, 0x034)[0] == len(nested)
    assert nested[0x180:0x1A0] == hashlib.sha256(nested[0x000:0x180]).digest(), "nested outer SHA-256 mismatch"
    assert nested[0x2C0:0x2E0] == hashlib.sha256(nested[0x280:0x2C0] + nested[0x3C0:]).digest(), "nested inner SHA-256 mismatch"

    sec1_off = struct.unpack_from("<I", nested, 0x2B8)[0]
    sec1_len = struct.unpack_from("<I", nested, 0x2BC)[0]
    assert sec1_len == len(expected_hnv)
    assert nested[sec1_off : sec1_off + sec1_len] == expected_hnv, "BMW1 factory HNV$ mismatch!"

    return {
        "outer_size": len(data),
        "lzma_size": comp_len,
        "nested_size": len(nested),
        "code_size": struct.unpack_from("<I", nested, 0x2B0)[0],
        "hnv_offset": sec1_off,
        "hnv_size": sec1_len,
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stock_hnv = extract_stock_hnv()
    build_sdk_app()
    verify_rom_map()
    verify_no_cloud_strings()

    # Load SDK-generated uncompressed nested image & inject BMW1 factory HNV$
    nested_src = SDK_DIR / "build/build_tmp/cache/Hi3861L_okam_doorbell_ota_temp.bin"
    nested = bytearray(nested_src.read_bytes())
    sec1_off = struct.unpack_from("<I", nested, 0x2B8)[0]
    sec1_len = struct.unpack_from("<I", nested, 0x2BC)[0]
    assert sec1_len == 0x1000, f"unexpected SDK sec1 len: {sec1_len:#x}"
    nested[sec1_off : sec1_off + sec1_len] = stock_hnv
    recompute_hi3861l_hashes(nested)

    nested_patched = OUT_DIR / "bmw1_hi3861l_nested.bin"
    nested_lzma = OUT_DIR / "bmw1_hi3861l_nested.lzma"
    nested_patched.write_bytes(nested)

    # Compress with Huawei's exact lzma_tool (same command as build/scripts/make_upg_file.py)
    lzma_tool = SDK_DIR / "tools/lzma_tool/lzma_tool"
    subprocess.run(
        [str(lzma_tool), "-d16", "-lc2", "-lp2", "e", str(nested_patched), str(nested_lzma)],
        check=True,
    )
    comp = nested_lzma.read_bytes()

    # Build outer container using SDK's exact outer header template (0x000..0x3bf)
    sdk_outer = (SDK_DIR / "output/bin/Hi3861L_okam_doorbell_ota.bin").read_bytes()
    pad_len = (16 - ((0x3C0 + len(comp)) % 16)) % 16
    total_len = 0x3C0 + len(comp) + pad_len
    body_len = total_len - 0x280

    outer = bytearray(sdk_outer[:0x3C0]) + bytearray(comp) + bytearray(pad_len)
    struct.pack_into("<I", outer, 0x00C, body_len)      # section_len
    struct.pack_into("<I", outer, 0x034, total_len)     # file_len
    struct.pack_into("<I", outer, 0x2B0, len(comp))     # section0_len (exact LZMA length)
    recompute_hi3861l_hashes(outer)

    out_bin = OUT_DIR / "bmw1_hi3861l_type99.bin"
    out_bin.write_bytes(outer)

    info = verify_hi3861l_container(bytes(outer), stock_hnv)
    print("HI3861L BUILD & VERIFICATION PASSED:")
    for k, v in info.items():
        print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
