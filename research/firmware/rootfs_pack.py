#!/usr/bin/env python3
"""Rebuild the camera's rootfs image from a patched cpio.

The container, exactly as measured
----------------------------------
This is not standard lzop, and the differences cost real time to find, so they
are written down here rather than rediscovered.

    mtd3 (4 MB) holds an LZO-compressed cpio named `rootfs_camera.cpio`.
    upgrade.sh writes an upgrade file to mtd3 raw, so the flash content *is*
    this stream, starting with the full 9-byte lzop magic.

    In the vendor .bin the first 4 magic bytes are overwritten by the
    partition's length field (0x30e058 = `57 33 3e 00` = 0x3e3357 = the stream
    length), leaving `00 0d 0a 1a 0a` visible at 0x30e05c. That overlap is a
    container artefact, not the flash layout.

    Stream header:
        magic        89 4c 5a 4f 00 0d 0a 1a 0a
        version      u16 BE   0x1030
        lib          u16 BE   0x2060
        needed       u16 BE   0x0940
        method       u8       3
        level        u8       9
        flags        u32 LE   0x01000003
        mode         u32 LE
        mtime        u32 LE
        gmtdiff      u32 LE
        namelen      u8
        name         namelen bytes ("rootfs_camera.cpio")
        vendor       u32      (4 bytes, purpose unknown; the decompressor ignores it)

    Block: 12 bytes of header, then the payload --
        dst_len      u32 BE   decompressed size (0x40000 = 262144)
        src_len      u32 BE   compressed size      <-- lzo_decomp.py did NOT
        adler32      u32 BE   adler32 of the *decompressed* block
        data         src_len bytes (lzo1x)

      `lzo_decomp.py` treats those first eight bytes as two optional checksums
      and binary-searches for the compressed length instead of reading it. It
      works, but by search rather than by parsing. The layout above was
      confirmed by checking all 37 blocks of the stock image: every src_len
      field equals the consumed length exactly, and every adler32 matches.

    Terminator: dst_len == 0 (4 zero bytes).

Compression
-----------
The vendor used lzo1x_999 (14 * 16384 * sizeof(short) work memory). Measured on
block 1 of the stock image: lzo1x_1 gives 174,935 bytes, lzo1x_1_15 177,008,
lzo1x_999 135,804 -- against the vendor's 135,734. The 70-byte difference is
version noise and does not matter: nothing verifies the compressed bytes, only
that the stream decompresses to the right cpio with matching adler32.

Usage
-----
    ./rootfs_pack.py cpio_in rootfs.img              # raw mtd3 image (full magic)
    ./rootfs_pack.py cpio_in out.bin --container     # .bin body (magic overwritten)
    ./rootfs_pack.py cpio_in out.img --verify        # write, then decompress and compare
"""
import argparse
import ctypes
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lzo_decomp import decompress_block          # noqa: E402

MAGIC = bytes.fromhex("894c5a4f000d0a1a0a")
BLOCK = 0x40000                                  # 262,144, as the vendor uses
NAME = b"rootfs_camera.cpio"
VENDOR4 = bytes.fromhex("b5330ad9")              # copied from the stock image

_LZO = ctypes.CDLL("liblzo2.so.2")
_LZO.lzo1x_999_compress.argtypes = [ctypes.c_char_p, ctypes.c_size_t,
                                    ctypes.c_char_p, ctypes.POINTER(ctypes.c_size_t),
                                    ctypes.c_void_p]
_LZO.lzo1x_999_compress.restype = ctypes.c_int
#: LZO1X_999_MEM_COMPRESS = 14 * 16384 * sizeof(short)
_WORK = ctypes.create_string_buffer(14 * 16384 * 2 + 1024)


def lzo999(data: bytes) -> bytes:
    buf = ctypes.create_string_buffer(len(data) + len(data) // 16 + 64 + 3)
    n = ctypes.c_size_t(len(buf))
    rc = _LZO.lzo1x_999_compress(data, len(data), buf, ctypes.byref(n), _WORK)
    if rc != 0:
        raise RuntimeError(f"lzo1x_999_compress rc={rc}")
    return buf.raw[:n.value]


def build_stream(cpio: bytes, *, magic: bytes = MAGIC,
                 mode: int = 0o100644, mtime: int = 0) -> bytes:
    """Wrap `cpio` in the vendor's lzop variant."""
    head = bytearray()
    head += magic
    head += struct.pack(">HHH", 0x1030, 0x2060, 0x0940)
    head += bytes((3, 9))
    head += struct.pack("<I", 0x01000003)        # flags
    head += struct.pack("<III", mode, mtime, 0)  # mode, mtime, gmtdiff
    head += bytes((len(NAME),))
    head += NAME
    head += VENDOR4

    body = bytearray()
    for off in range(0, len(cpio), BLOCK):
        chunk = cpio[off:off + BLOCK]
        comp = lzo999(chunk)
        body += struct.pack(">III", len(chunk), len(comp),
                            zlib.adler32(chunk) & 0xffffffff)
        body += comp
    body += struct.pack(">I", 0)                 # terminator

    return bytes(head + body)


def verify(stream: bytes, expect: bytes) -> tuple[bool, str]:
    """Decompress `stream` and compare with `expect`. Returns (ok, detail)."""
    off = 0
    if stream[:9] != MAGIC:
        return False, f"stream does not start with the lzop magic: {stream[:9].hex(' ')}"
    off = 9
    ver, lib, need = struct.unpack(">HHH", stream[off:off + 6]); off += 6
    method, level = stream[off], stream[off + 1]; off += 2
    flags, = struct.unpack("<I", stream[off:off + 4]); off += 4
    mode, mtime, gmtdiff = struct.unpack("<III", stream[off:off + 12]); off += 12
    namelen = stream[off]; off += 1
    name = stream[off:off + namelen]; off += namelen + 4      # + vendor field

    out = bytearray()
    blocks = 0
    while True:
        dst, = struct.unpack(">I", stream[off:off + 4])
        if dst == 0:
            off += 4
            break
        src, adler = struct.unpack(">II", stream[off + 4:off + 12])
        comp = stream[off + 12:off + 12 + src]
        res, consumed = decompress_block(comp, dst)
        if consumed != src:
            return False, f"block {blocks+1}: src_len={src} but consumed={consumed}"
        if len(res) != dst:
            return False, f"block {blocks+1}: dst_len={dst} but got {len(res)}"
        if (zlib.adler32(res) & 0xffffffff) != adler:
            return False, (f"block {blocks+1}: adler32 {adler:#010x} != "
                           f"{zlib.adler32(res) & 0xffffffff:#010x}")
        out += res
        off += 12 + src
        blocks += 1

    detail = (f"{blocks} blocks, {len(out):,} bytes decompressed, "
              f"stream {len(stream):,} bytes "
              f"(header {name.decode('latin1')!r}, ver {ver:#x}, level {level})")
    if bytes(out) != expect:
        return False, detail + " -- CONTENT DIFFERS"
    return True, detail


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cpio")
    ap.add_argument("out")
    ap.add_argument("--container", action="store_true",
                    help="overwrite the magic's first 4 bytes with the stream "
                         "length, as the vendor .bin does")
    ap.add_argument("--verify", action="store_true",
                    help="decompress the result and compare with the input")
    ap.add_argument("--mtime", type=lambda s: int(s, 0), default=0)
    a = ap.parse_args()

    cpio = Path(a.cpio).read_bytes()
    stream = build_stream(cpio, mtime=a.mtime)
    print(f"  cpio      {len(cpio):,} bytes")
    print(f"  stream    {len(stream):,} bytes  "
          f"({len(stream)/len(cpio)*100:.1f}% of input)")

    if a.container:
        stream = struct.pack("<I", len(stream)) + stream[4:]
        print("  container mode: magic's first 4 bytes replaced with the length")

    Path(a.out).write_bytes(stream)
    print(f"  wrote {a.out}")

    if a.verify:
        ok, detail = verify(build_stream(cpio, mtime=a.mtime), cpio)
        print(f"  verify (raw stream): {'PASS' if ok else 'FAIL'}  {detail}")
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
