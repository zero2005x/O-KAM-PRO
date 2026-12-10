#!/usr/bin/env python3
"""Read-only parser for the Hi3861L WiFi firmware partition (type=99).

The O-KAM Pro / BMW1 firmware container (fw 48.101.170.15) carries four
partitions.  Partition #4 is type=99, 378,080 bytes, and is NOT an encrypted
system/param image: its header names it "Hi3861L" and encoder's own upgrade
code dispatches type 99 to hi_3861L_update_process_ota().

Corrected layout (2026-10-24, second pass):

    0x000..0x27f  outer header (640 bytes)
                  0x000 magic 0x3c78961e
                  0x008 header_size 0x280
                  0x00c body_size   0x5c260
                  0x010 "Hi3861L"
                  0x030 sub_magic   0x444200f0
                  0x180 SHA-256(0x000..0x17f), 0x1a0..0x27f zero
    0x280..0x3bf  inner header (320 bytes) = body[0x000..0x13f]
                  0x00 magic, 0x08 image_size 0x3f0000, 0x0c version
                  0x2c 0x3c0, 0x30 0x94a88, 0x38 0x94e48, 0x3c 0x1000
                  0x40 32-byte hash field, 0x60..0x13f zero
    0x3c0..0x5c4d0 payload (0x5c111 = 377,105 bytes)
                  raw LZMA1-alone: 6e 00 00 01 00 50 5e 09 00 00 00 00 00 00 ...
                  decompresses to 613,968 bytes = a second Hi3861L container
    0x5c4d1..0x5c4df trailer (15 zero bytes, pads partition to 32-byte alignment)
    0x5c4e0 = 378,080 = total size

Nested container (after LZMA):

    0x000..0x27f  header, name "Hi3861L", SHA-256 at 0x180 (verified)
    0x280..       body (0x95bd0 = 613,328 bytes)
                  body[0x000..0x13f] header; body[0x140..] RISC-V code/data

The script never writes the input, never executes target code, and makes no
network calls.  It uses only the Python standard library (lzma, hashlib).

Exit codes: 0 parsed, 1 parsed with warnings, 2 invalid input.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import lzma
import math
import re
import struct
import sys
import zlib
from collections import Counter
from pathlib import Path

DEFAULT_FIRMWARE = Path(__file__).with_name("firmware_48.101.170.15.bin")
DEFAULT_OFFSET = 0x6F2058
PART_HEADER_SIZE = 16
EXPECTED_SIZE = 378_080
OUTER_HEADER_SIZE = 0x280
OUTER_BODY_SIZE = 0x5C260
INNER_HEADER_SIZE = 0x140
PAYLOAD_OFFSET = 0x3C0
PAYLOAD_LENGTH = 0x5C111
TRAILER_OFFSET = 0x5C4D1
TRAILER_LENGTH = 0x0F
MAGIC = 0x3C78961E
SUB_MAGIC = 0x444200F0

SIGNATURES = [
    ("hi3861l", b"\x1e\x96\x78\x3c", "Hi3861L container magic"),
    ("sub_header", b"\xf0\x00\x42\x44", "0x444200f0 sub-header magic"),
    ("gzip", b"\x1f\x8b\x08", "gzip/deflate"),
    ("xz", b"\xfd7zXZ\x00", "xz/lzma2"),
    ("zstd", b"\x28\xb5\x2f\xfd", "zstd"),
    ("lz4_frame", b"\x04\x22\x4d\x18", "lz4 frame"),
    ("elf", b"\x7fELF", "ELF"),
    ("uimage", b"\x27\x05\x19\x56", "uImage"),
    ("squashfs_le", b"hsqs", "squashfs LE"),
    ("squashfs_be", b"sqsh", "squashfs BE"),
    ("cpio_newc", b"070701", "cpio newc"),
    ("cpio_crc", b"070702", "cpio crc"),
]


def entropy(data: bytes) -> float:
    if not data:
        return 0.0
    counts = Counter(data)
    n = len(data)
    return -sum((v / n) * math.log2(v / n) for v in counts.values())


def u32(data: bytes, off: int) -> int:
    return struct.unpack_from("<I", data, off)[0]


def u64(data: bytes, off: int) -> int:
    return struct.unpack_from("<Q", data, off)[0]


def cstr(data: bytes, off: int, size: int) -> str:
    raw = data[off:off + size].split(b"\x00", 1)[0]
    return raw.decode("ascii", "replace")


def sha256_candidates(field: bytes, candidates: list[tuple[str, bytes]]) -> list[str]:
    return [name for name, blob in candidates
            if field and hashlib.sha256(blob).digest() == field]


def alignment_stats(data: bytes) -> dict[str, int]:
    blocks = [data[i:i + 16] for i in range(0, len(data) - 15, 16)]
    unique = len(set(blocks))
    return {
        "bytes": len(data),
        "mod16": len(data) % 16,
        "blocks16": len(blocks),
        "unique_blocks16": unique,
        "repeated_blocks16": len(blocks) - unique,
    }


def printable_runs(data: bytes, minimum: int = 8, limit: int = 20) -> list[dict]:
    runs = []
    for m in re.finditer(rb"[ -~]{%d,}" % minimum, data):
        runs.append({"offset": m.start(), "text": m.group().decode("ascii", "replace")})
        if len(runs) >= limit:
            break
    return runs


def parse_outer_header(part: bytes) -> dict:
    hdr = part[:OUTER_HEADER_SIZE]
    sha_field = hdr[0x180:0x1A0]
    sha_calc = hashlib.sha256(hdr[:0x180]).digest()

    nonzero = []
    for off in range(0, 0x180, 4):
        value = u32(hdr, off)
        if value:
            nonzero.append({"offset": off, "value": value, "hex": f"0x{value:08x}"})

    return {
        "magic": f"0x{u32(hdr, 0x00):08x}",
        "magic_ok": u32(hdr, 0x00) == MAGIC,
        "reserved_04": u32(hdr, 0x04),
        "header_size": u32(hdr, 0x08),
        "body_size": u32(hdr, 0x0C),
        "name": cstr(hdr, 0x10, 16),
        "sub_magic": f"0x{u32(hdr, 0x30):08x}",
        "sub_magic_ok": u32(hdr, 0x30) == SUB_MAGIC,
        "total_size": u32(hdr, 0x34),
        "field_38": u32(hdr, 0x38),
        "field_3c": u32(hdr, 0x3C),
        "sha256_field": sha_field.hex(),
        "sha256_calc": sha_calc.hex(),
        "sha256_ok": sha_field == sha_calc,
        "sha256_covers": "0x000..0x17f",
        "padding_1a0_27f_zero": all(b == 0 for b in hdr[0x1A0:0x280]),
        "reserved_20_2f_zero": all(b == 0 for b in hdr[0x20:0x30]),
        "zero_40_17f": all(b == 0 for b in hdr[0x40:0x180]),
        "nonzero_u32": nonzero,
    }


def parse_inner_header(body: bytes) -> dict:
    hdr = body[:INNER_HEADER_SIZE]
    field = hdr[0x40:0x60]
    matches = sha256_candidates(field, [
        ("sha256(inner[0x00:0x40])", hdr[:0x40]),
        ("sha256(inner[0x00:0x140])", hdr),
        ("sha256(body[0x140:])", body[INNER_HEADER_SIZE:]),
        ("sha256(body)", body),
    ])
    return {
        "offset": OUTER_HEADER_SIZE,
        "length": INNER_HEADER_SIZE,
        "magic": f"0x{u32(hdr, 0x00):08x}",
        "magic_ok": u32(hdr, 0x00) == MAGIC,
        "reserved_04": u32(hdr, 0x04),
        "image_size": u32(hdr, 0x08),
        "version": u32(hdr, 0x0C),
        "field_2c": u32(hdr, 0x2C),
        "field_30": u32(hdr, 0x30),
        "field_38": u32(hdr, 0x38),
        "field_3c": u32(hdr, 0x3C),
        "hash_field_40_5f": field.hex(),
        "hash_matches": matches,
        "padding_60_13f_zero": all(b == 0 for b in hdr[0x60:0x140]),
    }


def parse_lzma(payload: bytes) -> dict:
    props = payload[0] if payload else None
    dict_size = u32(payload, 1) if len(payload) >= 5 else None
    usize = u64(payload, 5) if len(payload) >= 13 else None
    out = None
    error = None
    try:
        out = lzma.decompress(payload, format=lzma.FORMAT_ALONE)
    except Exception as exc:  # lzma.LZMAError and others
        error = str(exc)
    return {
        "format": "lzma1-alone (candidate)",
        "props": f"0x{props:02x}" if props is not None else None,
        "dict_size": dict_size,
        "uncompressed_size_field": usize,
        "decompressed_size": len(out) if out is not None else None,
        "ok": out is not None,
        "error": error,
        "data": out,
    }


def parse_nested(data: bytes) -> dict:
    if len(data) < 0x280:
        return {"ok": False, "error": "nested data shorter than 0x280"}
    hdr = data[:0x280]
    magic = u32(hdr, 0x00)
    hdr_size = u32(hdr, 0x08)
    body_size = u32(hdr, 0x0C)
    sha_field = hdr[0x180:0x1A0]
    sha_calc = hashlib.sha256(hdr[:0x180]).digest()
    body = data[hdr_size:hdr_size + body_size] if body_size else b""
    body_hdr = body[:0x140]
    body_field = body_hdr[0x40:0x60] if len(body_hdr) >= 0x60 else b""
    body_matches = sha256_candidates(body_field, [
        ("sha256(body[0x00:0x40])", body[:0x40]),
        ("sha256(body[0x00:0x140])", body[:0x140]),
        ("sha256(body[0x140:])", body[0x140:]),
        ("sha256(body)", body),
    ]) if body_field else []

    body_info = {
        "offset": hdr_size,
        "size": len(body),
        "magic": f"0x{u32(body, 0x00):08x}" if len(body) >= 4 else None,
        "image_size": u32(body, 0x08) if len(body) >= 12 else None,
        "version": u32(body, 0x0C) if len(body) >= 16 else None,
        "field_2c": u32(body, 0x2C) if len(body) >= 0x30 else None,
        "field_30": u32(body, 0x30) if len(body) >= 0x34 else None,
        "field_38": u32(body, 0x38) if len(body) >= 0x3C else None,
        "field_3c": u32(body, 0x3C) if len(body) >= 0x40 else None,
        "hash_field_40_5f": body_field.hex(),
        "hash_matches": body_matches,
        "code_offset": 0x140,
        "code_first_u32": f"0x{u32(body, 0x140):08x}" if len(body) >= 0x144 else None,
        "code_head_hex": body[0x140:0x160].hex() if len(body) >= 0x160 else None,
        "entropy_0_140": round(entropy(body[:0x140]), 4),
        "entropy_140_end": round(entropy(body[0x140:]), 4),
        "alignment": alignment_stats(body[0x140:]),
    }
    return {
        "ok": magic == MAGIC and hdr_size == 0x280 and sha_field == sha_calc,
        "magic": f"0x{magic:08x}",
        "magic_ok": magic == MAGIC,
        "header_size": hdr_size,
        "body_size": body_size,
        "name": cstr(hdr, 0x10, 16),
        "sub_magic": f"0x{u32(hdr, 0x30):08x}",
        "total_size": u32(hdr, 0x34),
        "sha256_field": sha_field.hex(),
        "sha256_calc": sha_calc.hex(),
        "sha256_ok": sha_field == sha_calc,
        "padding_1a0_27f_zero": all(b == 0 for b in hdr[0x1A0:0x280]),
        "body": body_info,
        "header_hex": hdr[:0x40].hex(),
    }


def parse(part: bytes) -> dict:
    warnings = []
    if len(part) != EXPECTED_SIZE:
        warnings.append(f"partition size {len(part)} != expected {EXPECTED_SIZE}")
    if len(part) < OUTER_HEADER_SIZE + OUTER_BODY_SIZE:
        return {"ok": False, "warnings": warnings + ["partition shorter than header+body"]}

    outer = parse_outer_header(part)
    body = part[OUTER_HEADER_SIZE:OUTER_HEADER_SIZE + OUTER_BODY_SIZE]
    inner = parse_inner_header(body)

    if PAYLOAD_OFFSET + PAYLOAD_LENGTH + TRAILER_LENGTH != len(part):
        warnings.append(
            "payload/trailer math does not close: "
            f"0x{PAYLOAD_OFFSET:x}+0x{PAYLOAD_LENGTH:x}+0x{TRAILER_LENGTH:x}"
            f" != {len(part)}"
        )

    payload = part[PAYLOAD_OFFSET:PAYLOAD_OFFSET + PAYLOAD_LENGTH]
    trailer = part[TRAILER_OFFSET:TRAILER_OFFSET + TRAILER_LENGTH]
    lz = parse_lzma(payload)
    nested = parse_nested(lz["data"]) if lz["data"] is not None else None

    if not outer["magic_ok"] or not outer["sub_magic_ok"]:
        warnings.append("outer header magic mismatch")
    if not outer["sha256_ok"]:
        warnings.append("outer header SHA-256 does not match 0x180..0x19f")
    if not inner["magic_ok"]:
        warnings.append("inner header magic mismatch")
    if not lz["ok"]:
        warnings.append(f"LZMA decompression failed: {lz['error']}")
    if nested is not None and not nested["sha256_ok"]:
        warnings.append("nested header SHA-256 mismatch")
    if trailer != b"\x00" * TRAILER_LENGTH:
        warnings.append("trailer is not 15 zero bytes")

    lz_public = {k: v for k, v in lz.items() if k != "data"}
    return {
        "ok": not warnings,
        "partition": {
            "size": len(part),
            "sha256": hashlib.sha256(part).hexdigest(),
            "crc32": f"0x{zlib.crc32(part) & 0xFFFFFFFF:08x}",
            "alignment32": len(part) % 32,
        },
        "outer_header": outer,
        "inner_header": inner,
        "payload": {
            "offset": PAYLOAD_OFFSET,
            "length": PAYLOAD_LENGTH,
            "lzma": lz_public,
            "trailer_offset": TRAILER_OFFSET,
            "trailer_length": TRAILER_LENGTH,
            "trailer_hex": trailer.hex(),
            "trailer_zero": trailer == b"\x00" * TRAILER_LENGTH,
        },
        "nested": nested,
        "warnings": warnings,
        "notes": [
            "The inner 32-byte hash field and the nested body hash field do not "
            "match the tested SHA-256 candidates; this is retained as an "
            "unresolved semantic, not a structural failure.",
        ],
        "limitations": [
            "The 32-byte inner hash field and the nested body hash field do not "
            "match the tested SHA-256 candidates; their meaning (hash, HMAC, or "
            "signature) is unresolved.",
            "The nested body is RISC-V-like code/data; no execution or full "
            "disassembly is performed here.",
            "The 3861L bootloader's own verification policy is not observable "
            "from this host-side container.",
            "Command IDs in the separate 45-byte host-command table are not "
            "resolved by this script.",
        ],
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", nargs="?", default=str(DEFAULT_FIRMWARE),
                        help="firmware .bin (default: %(default)s)")
    parser.add_argument("--offset", default=hex(DEFAULT_OFFSET),
                        help="partition header file offset (default: 0x6f2058)")
    parser.add_argument("--partition", action="store_true",
                        help="input is the bare 378080-byte partition (offset 0)")
    parser.add_argument("--json", metavar="PATH", help="write structured JSON")
    parser.add_argument("--extract-payload", metavar="PATH",
                        help="write the 0x5c111-byte LZMA payload to PATH")
    parser.add_argument("--extract-nested", metavar="PATH",
                        help="write the decompressed 613968-byte container to PATH")
    args = parser.parse_args(argv)

    path = Path(args.firmware)
    if not path.is_file():
        print(f"error: not a file: {path}", file=sys.stderr)
        return 2
    data = path.read_bytes()

    if args.partition:
        offset = 0
    else:
        try:
            offset = int(args.offset, 0)
        except ValueError:
            print(f"error: bad offset: {args.offset}", file=sys.stderr)
            return 2

    part_header = None
    probe = data[offset:offset + PART_HEADER_SIZE]
    if len(probe) == PART_HEADER_SIZE:
        ptype, poffset, psize, pcrc = struct.unpack("<4I", probe)
        if ptype == 99 and psize == EXPECTED_SIZE:
            part_header = {"type": ptype, "offset": poffset, "size": psize,
                           "crc32": f"0x{pcrc:08x}"}
            offset += PART_HEADER_SIZE
    part = data[offset:offset + EXPECTED_SIZE]
    if len(part) < EXPECTED_SIZE:
        print(f"error: input ends at {len(part)} bytes, need {EXPECTED_SIZE}",
              file=sys.stderr)
        return 2

    result = parse(part)
    result["source"] = {"path": str(path), "offset": offset,
                        "partition_header": part_header}

    if args.json:
        Path(args.json).write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                                   encoding="utf-8")
    payload = part[PAYLOAD_OFFSET:PAYLOAD_OFFSET + PAYLOAD_LENGTH]
    if args.extract_payload:
        Path(args.extract_payload).write_bytes(payload)
    lz = parse_lzma(payload)
    if args.extract_nested and lz["data"] is not None:
        Path(args.extract_nested).write_bytes(lz["data"])

    o = result.get("outer_header", {})
    i = result.get("inner_header", {})
    p = result.get("payload", {})
    n = result.get("nested") or {}
    part_meta = result.get("partition", {})

    print(f"source        : {path} @ 0x{offset:x}")
    if part_header:
        print(f"part header   : type={part_header['type']} "
              f"offset=0x{part_header['offset']:x} size={part_header['size']} "
              f"crc32={part_header['crc32']}")
    print(f"partition     : {len(part)} bytes  sha256={part_meta.get('sha256', '?')[:16]}…  "
          f"mod32={part_meta.get('alignment32')}")
    print(f"outer header  : magic={o.get('magic')} name={o.get('name')!r} "
          f"hdr={o.get('header_size')} body={o.get('body_size')} "
          f"sha256_match={o.get('sha256_ok')}")
    print(f"inner header  : magic={i.get('magic')} image_size=0x{i.get('image_size', 0):x} "
          f"version={i.get('version')} hash_matches={i.get('hash_matches')}")
    print(f"payload       : offset=0x{p.get('offset', 0):x} length=0x{p.get('length', 0):x} "
          f"lzma={p.get('lzma', {}).get('ok')} "
          f"usize_field={p.get('lzma', {}).get('uncompressed_size_field')} "
          f"decompressed={p.get('lzma', {}).get('decompressed_size')}")
    if n:
        print(f"nested        : magic={n.get('magic')} name={n.get('name')!r} "
              f"hdr={n.get('header_size')} body={n.get('body_size')} "
              f"sha256_match={n.get('sha256_ok')}")
        nb = n.get("body", {})
        print(f"nested body   : image_size=0x{nb.get('image_size', 0):x} version={nb.get('version')} "
              f"hash_matches={nb.get('hash_matches')} code@0x{nb.get('code_offset', 0):x} "
              f"first={nb.get('code_first_u32')}")
        print(f"nested entropy: 0..0x140={nb.get('entropy_0_140')} 0x140..={nb.get('entropy_140_end')}")
    print(f"trailer       : 0x{p.get('trailer_offset', 0):x} len={p.get('trailer_length')} "
          f"zero={p.get('trailer_zero')}")
    print(f"warnings      : {result.get('warnings')}")
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
