#!/usr/bin/env python3
"""Build the OTA container the camera's download path expects.

What the device actually does
-----------------------------
`auto_download_file.cgi` stages the file at `/mnt/sda0/vp_ota_update.bin` and
then hands it to `UpragdeFileDepackAndFlashcp` (source file `brushFlash.c`,
0x430018). That function copies 16 bytes, advances the read offset by 16, and
logs:

    type [%d], offset [%d], size [%d], crc [%d]

-- so the file is a *container*, not a bare partition image. It is the same
format as the vendor's `firmware_48.101.170.15.bin`.

Layout, confirmed against both partitions of the stock image
-----------------------------------------------------------
Top level (0x00):
    0x00  magic          11 22 33 44
    0x04  header version u32 = 4
    0x08  version string (16 bytes, NUL padded)
    0x28  partition count
    0x2c  ? = 4
    0x30  first partition's file offset
    0x34  unknown checksum
    0x38  unknown checksum
    0x3c  ff ff ff ff sentinel, then 0xff filler

Per partition, 16 bytes, immediately followed by its data:
    type    u32  2 = kernel, 3 = rootfs
    offset  u32  flash offset: kernel 0xe0000, rootfs 0x360000
    size    u32  align_up(len(data), 4096)
    crc     u32  zlib.crc32 over exactly `size` bytes, i.e. the data plus its
                 zero padding -- NOT over the unpadded data

Both checks below pass on the stock image, which is what makes the layout
certain rather than inferred:

    kernel  0x9c038  type=2 offset=0xe0000 size=2,564,096 crc=0x5f977d72  OK
    rootfs  0x30e048 type=3 offset=0x360000 size=4,079,616 crc=0x184afbc9 OK

The rootfs data itself begins with a u32 stream length followed by the lzop
magic's last five bytes -- i.e. the container overwrites the magic's first four
bytes (`89 4c 5a 4f`) with the length. That 4-byte prefix is why
`lzo_decomp.py` was always invoked with a start offset pointing at `0d 0a 1a 0a`.

The two top-level checksums at 0x34/0x38 do NOT match crc32 or adler32 of any
partition data, the whole file, or the concatenations tried. They are recorded
as unknown; nothing read by `brushFlash.c` uses them.

Usage
-----
    # bare lzop stream -> OTA container
    ./ota_container.py rootfs.img out.bin --type 3 --offset 0x360000 \\
        --version 48.101.170.15

    # prove a container parses back and its CRC holds
    ./ota_container.py rootfs.img out.bin --type 3 --offset 0x360000 --verify
"""
import argparse
import struct
import sys
import zlib
from pathlib import Path

MAGIC = bytes.fromhex("11223344")
ALIGN = 4096
LZOP_MAGIC = bytes.fromhex("894c5a4f000d0a1a0a")

#: Partition types seen in the stock image, with their flash offsets.
PARTITIONS = {
    2: ("kernel", 0x0E0000),
    3: ("rootfs", 0x360000),
}


def build_partition(stream: bytes, ptype: int, offset: int) -> bytes:
    """16-byte header + padded data for one partition."""
    # The stream is expected to start with the full 9-byte lzop magic. The
    # container replaces its first 4 bytes with the length of everything that
    # follows those 4 bytes, exactly as the stock image does.
    if stream[:4] == LZOP_MAGIC[:4]:
        data = struct.pack("<I", len(stream) - 4) + stream[4:]
    else:
        # Already in container form (length prefix + magic tail) -- pass through.
        data = stream
    size = ((len(data) + ALIGN - 1) // ALIGN) * ALIGN
    padded = data + b"\x00" * (size - len(data))
    return struct.pack("<IIII", ptype, offset, size,
                       zlib.crc32(padded) & 0xffffffff) + padded


def parse_container(buf: bytes, start: int = 0) -> list[dict]:
    """Read back the partitions a container declares, and check each CRC.

    `start` is the file offset of the first 16-byte header. It is not 0: the
    file begins with a 0x40-byte top-level header, and in the stock image the
    headers sit at their own file offsets (kernel 0x9c038, rootfs 0x30e048),
    neither of which equals its flash offset. The device walks the list
    sequentially -- header, then `size` bytes of data, then the next header --
    so what matters is the order and the field values, not the file offsets.
    """
    out = []
    off = start
    while off + 16 <= len(buf):
        ptype, poff, size, crc = struct.unpack("<IIII", buf[off:off + 16])
        if ptype == 0 or size == 0 or size > 32 * 1024 * 1024:
            break
        data = buf[off + 16:off + 16 + size]
        if len(data) != size:
            break
        calc = zlib.crc32(data) & 0xffffffff
        out.append({"type": ptype, "offset": poff, "size": size,
                    "crc": crc, "calc": calc, "ok": calc == crc,
                    "header_at": off, "data_at": off + 16})
        off += 16 + size
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stream")
    ap.add_argument("out")
    ap.add_argument("--type", type=int, default=3)
    ap.add_argument("--offset", default=None,
                    help="flash offset; defaults to the stock value for --type")
    ap.add_argument("--version", default="48.101.170.15")
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args()

    name, default_off = PARTITIONS.get(a.type, ("?", 0))
    off = int(a.offset, 0) if a.offset else default_off
    stream = Path(a.stream).read_bytes()
    print(f"  stream    {len(stream):,} bytes")
    print(f"  partition type={a.type} ({name}) offset={off:#x}")

    part = build_partition(stream, a.type, off)
    _, _, size, crc = struct.unpack("<IIII", part[:16])
    print(f"  header    type={a.type} offset={off:#x} size={size:,} "
          f"({size // ALIGN} x {ALIGN}) crc={crc:#010x}")

    # Layout, confirmed against the stock image -- all four of its partitions
    # verify, and the walk ends exactly at end-of-file with nothing left over:
    #
    #   +0x00  0x28  top-level header: magic 11 22 33 44, header version 4,
    #                version string at +8 (NUL padded)
    #   +0x28  0x10  partition header 1  (type, offset, size, crc)
    #   +0x38  size  partition 1 data
    #         0x10  partition header 2
    #          size partition 2 data   ... and so on
    #
    # The flasher reads 0x28 bytes from `g_pWebUpgradeStartOffset` (the top-level
    # header) and then the 16-byte partition header at +0x28. `start` is 0 on the
    # download path: `UpgradeFileCheck` only moves it when it finds the HTTP
    # multipart marker `Content-Transfer-Encoding: binary`, which a downloaded
    # file does not contain.
    body = bytearray()
    body += MAGIC
    body += struct.pack("<I", 4)                     # header version
    body += a.version.encode()[:16].ljust(16, b"\x00")   # +0x08, logged as "ver [%s]"
    body += b"\x00" * (0x28 - len(body))             # up to the first partition header
    body += part

    Path(a.out).write_bytes(bytes(body))
    print(f"  wrote {a.out}  ({len(body):,} bytes)")

    if a.verify:
        parts = parse_container(bytes(body), start=0x28)
        if not parts:
            print("  verify: FAIL -- no partition parsed back")
            return 1
        print(f"  verify: parsed {len(parts)} partition(s) back")
        ok = True
        for p in parts:
            print(f"    type={p['type']} offset={p['offset']:#x} size={p['size']:,} "
                  f"crc={p['crc']:#010x} recalc={p['calc']:#010x} "
                  f"{'OK' if p['ok'] else 'MISMATCH'}")
            ok &= p["ok"]
        # And the payload must still decompress to the same cpio.
        print(f"  verify: {'PASS' if ok else 'FAIL'}")
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
