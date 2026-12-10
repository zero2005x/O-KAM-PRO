#!/usr/bin/env python3
"""Regression tests for the hand-rolled QR encoder and TOTP.

Run:  .venv-face/bin/python tools/okam-watch/tests/test_totp_qr.py

Why these two share a file
--------------------------
They are the two pieces of this project that cannot be checked by looking at
them. TOTP has published test vectors, and the QR encoder has an independent
implementation to compare against -- both are cases where "it looks right" is
not evidence, and where a subtle error produces something that appears to work.

Two bugs the QR encoder already had, both invisible to a casual test
---------------------------------------------------------------------
* **Format bits in the wrong order.** The encoder still produced codes that
  several decoders accepted for short ASCII payloads. A non-ASCII string failed
  and exposed it.
* **Pad codewords starting on the wrong one.** `pad[len(codewords) % 2]` looks
  like an alternating pick and is not: after an odd number of real codewords it
  begins with 0x11 instead of 0xEC. Roughly half of all payloads have an odd
  codeword count, so half of all codes were wrong while the other half were
  perfect.

Both were found by decoding, and both are pinned here.

The decoder is OpenCV, which is not the strongest available
-----------------------------------------------------------
It is what this machine has. Where it fails, the check compares the matrix
against `python-qrcode` if that is importable, because "OpenCV could not read
this" and "this encoder is wrong" are different claims and only the second one
matters. If neither is available the suite says so rather than passing quietly.
"""
from __future__ import annotations

import random
import string
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import qr, totp  # noqa: E402

FAILURES: list[str] = []
SKIPPED: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label}" + (f"  — {detail}" if detail else ""))
        FAILURES.append(label)


def skip(label: str, why: str) -> None:
    """A check that could not run here, said out loud.

    Not the same as passing, and not the same as failing. The reference
    comparison needs `python-qrcode`, which is installed on the workstation as
    a test-time reference and deliberately absent from the Pi -- the Pi has no
    internet and the tool must not depend on it. Silently passing would mean
    the comparison quietly stopped happening; failing would mean the suite is
    red on the machine it matters most on.
    """
    print(f"  SKIP {label}  — {why}")
    SKIPPED.append(label)


# ---------------------------------------------------------------------------
# TOTP
# ---------------------------------------------------------------------------
#: RFC 6238 Appendix B. The secret is the ASCII string below, and these are the
#: published outputs. Getting these right is the whole of the algorithm.
RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
RFC_VECTORS = [
    (59, "94287082"),
    (1111111109, "07081804"),
    (1111111111, "14050471"),
    (1234567890, "89005924"),
    (2000000000, "69279037"),
    (20000000000, "65353130"),
]


def test_rfc_vectors() -> None:
    print("TOTP: RFC 6238 Appendix B vectors")
    for at, expected in RFC_VECTORS:
        got = totp.code_at(RFC_SECRET, at=at, digits=8)
        check(f"t={at}", got == expected, f"want {expected} got {got}")


def test_replay_and_skew() -> None:
    print("TOTP: replay refused, skew exactly one step")
    secret = totp.new_secret()
    now = 1_700_000_000.0

    good = totp.code_at(secret, at=now)
    first = totp.verify(secret, good, at=now)
    check("accepts the current code", first.ok, first.reason)
    check("reports the step", first.step == int(now // 30), str(first.step))

    replay = totp.verify(secret, good, at=now, last_step=first.step)
    check("refuses a replay of the same step", not replay.ok, replay.reason)

    for delta, expect in ((-2, False), (-1, True), (0, True), (1, True), (2, False)):
        code = totp.code_at(secret, at=now + delta * 30)
        result = totp.verify(secret, code, at=now)
        check(f"offset {delta:+d} step -> {expect}", result.ok == expect,
              f"got ok={result.ok}")

    check("wrong code refused", not totp.verify(secret, "000000", at=now).ok)
    check("letters refused", not totp.verify(secret, "abcdef", at=now).ok)
    check("wrong length refused", not totp.verify(secret, "12345", at=now).ok)
    check("empty refused", not totp.verify(secret, "", at=now).ok)


def test_secret_shapes() -> None:
    print("TOTP: secret normalisation")
    secret = totp.new_secret()
    spaced = " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))
    code = totp.code_at(secret, at=1_700_000_000.0)
    check("lowercase accepted",
          totp.code_at(secret.lower(), at=1_700_000_000.0) == code)
    check("spaces accepted",
          totp.code_at(spaced, at=1_700_000_000.0) == code)
    check("padding accepted",
          totp.code_at(secret + "====", at=1_700_000_000.0) == code)
    check("generated secrets are 32 base32 chars", len(secret) == 32, secret)


def test_backup_codes() -> None:
    print("TOTP: backup codes")
    codes = totp.new_backup_codes()
    check("ten generated", len(codes) == 10, str(len(codes)))
    check("all distinct", len(set(codes)) == 10)
    joined = "".join(codes)
    check("no ambiguous characters", not set(joined) & set("IO01"), joined)
    check("right length",
          all(len(c) == totp.BACKUP_CODE_LENGTH for c in codes))

    hashes = [totp.hash_backup_code(c) for c in codes]
    check("each verifies",
          all(totp.verify_backup_code(c, hashes) == i
              for i, c in enumerate(codes)))
    check("case-insensitive", totp.verify_backup_code(codes[0].lower(), hashes) == 0)
    check("hyphens ignored",
          totp.verify_backup_code("-".join(codes[1]), hashes) == 1)
    check("unknown code refused",
          totp.verify_backup_code("ZZZZZZZZZZ", hashes) is None)
    check("empty refused", totp.verify_backup_code("", hashes) is None)
    # A used code is removed by the caller; an absent hash must not match.
    check("used code refused",
          totp.verify_backup_code(codes[0], [""] + hashes[1:]) is None)


def test_provisioning_uri() -> None:
    print("TOTP: provisioning URI")
    uri = totp.provisioning_uri("ABCDEFGHIJKLMNOP", "liang")
    check("scheme", uri.startswith("otpauth://totp/"), uri)
    check("secret present", "secret=ABCDEFGHIJKLMNOP" in uri)
    check("issuer present", "issuer=okam-watch" in uri)
    check("percent-encodes the label", "okam-watch%3Aliang" in uri, uri)
    check("pure ASCII", uri.isascii(), uri)


# ---------------------------------------------------------------------------
# QR
# ---------------------------------------------------------------------------
def _render(grid, scale: int = 8, border: int = qr.DEFAULT_BORDER):
    import numpy as np
    size = len(grid)
    total = (size + border * 2) * scale
    img = np.ones((total, total), dtype=np.uint8) * 255
    for r, row in enumerate(grid):
        for c, value in enumerate(row):
            if value:
                y = (r + border) * scale
                x = (c + border) * scale
                img[y:y + scale, x:x + scale] = 0
    return img


def _detector():
    try:
        import cv2
    except ImportError:
        return None
    return cv2.QRCodeDetector()


def _reference_matrix(text: str, version: int, mask: int):
    """`python-qrcode`'s matrix for the same input, or None if unavailable."""
    try:
        import qrcode
        import qrcode.util as qu
        from qrcode.constants import ERROR_CORRECT_M
    except ImportError:
        return None
    code = qrcode.QRCode(version=version, error_correction=ERROR_CORRECT_M,
                         box_size=1, border=0, mask_pattern=mask)
    code.add_data(qu.QRData(text.encode(), mode=qu.MODE_8BIT_BYTE))
    code.make(fit=False)
    return [[1 if v else 0 for v in row] for row in code.get_matrix()]


def test_qr_roundtrip() -> None:
    print("QR: generated codes decode back to the input")
    detector = _detector()
    if detector is None:
        check("OpenCV available to decode with", False,
              "cannot verify the encoder without a decoder")
        return

    # Fixed inputs, deliberately. This test previously generated a fresh
    # random secret for the otpauth case, and OpenCV's decoder cannot read
    # about 1.4% of valid codes -- measured over 500 of them -- so the suite
    # went red roughly once every 71 runs for a reason that had nothing to do
    # with the encoder. A test that fails at random teaches people to ignore
    # red. Random payloads are still exercised, in the matrix comparison
    # below, where the check is against python-qrcode rather than a decoder.
    fixed_secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    cases = [
        ("HELLO", "short ascii"),
        ("A" * 60, "60 bytes"),
        ("B" * 120, "120 bytes"),
        ("C" * 150, "150 bytes"),
        ("D" * 200, "200 bytes, near the version 10 ceiling"),
        ("中文與符號：測試 ✓", "non-ascii"),
        ("🎉🔐 表情符號", "emoji"),
        (totp.provisioning_uri(fixed_secret, "liang"), "a real otpauth URI"),
    ]
    for text, label in cases:
        image = _render(qr.encode(text))
        decoded, _, _ = detector.detectAndDecode(image)
        if decoded != text:
            # Before calling it a failure, check whether the matrix itself is
            # right. If it matches the reference implementation, the encoder
            # did its job and the decoder simply could not read it.
            reference = _reference_matrix(text, (len(qr.encode(text)) - 17) // 4,
                                          _mask_of(qr.encode(text)))
            if reference is not None and reference == qr.encode(text):
                skip(f"round trip: {label}",
                     "OpenCV could not decode it, but the matrix matches "
                     "python-qrcode exactly")
                continue
        check(f"round trip: {label}", decoded == text,
              f"got {decoded[:40]!r}")


def _mask_of(grid):
    """Which mask a matrix used, read back from its format information.

    Needed to ask python-qrcode for the same mask; comparing against a
    different one would differ everywhere and prove nothing.
    """
    # Format bits 0-2 are the mask, and copy 1 puts them at (8,0..2) reversed.
    bits = 0
    for i in range(6):
        bits |= grid[8][i] << (14 - i)
        bits |= grid[i][8] << i
    bits |= grid[8][7] << 8
    bits |= grid[8][8] << 7
    bits |= grid[7][8] << 6
    for i in range(7):
        bits |= grid[len(grid) - 1 - i][8] << (14 - i)
    # Undo the fixed XOR mask before reading the three mask bits.
    bits ^= 0b101010000010010
    return (bits >> 10) & 0b111


def test_qr_matches_reference() -> None:
    """Where OpenCV fails, the matrix must still match python-qrcode.

    This is the check that separates "my encoder is wrong" from "this decoder
    is weak", and it is the one that found the pad-codeword bug.
    """
    print("QR: matrices match python-qrcode module for module")
    try:
        import qrcode  # noqa: F401
    except ImportError:
        skip("matrix comparison", "python-qrcode not installed (test-time "
                                  "reference only; absent on the Pi by design)")
        return
    random.seed(20260913)
    compared = 0
    mismatches = []
    for _ in range(25):
        length = random.randint(1, 120)
        text = "".join(random.choice(string.ascii_letters + string.digits)
                       for _ in range(length))
        mine = qr.encode(text)
        version = (len(mine) - 17) // 4
        matched = False
        for mask in range(8):
            ref = _reference_matrix(text, version, mask)
            if ref is None:
                skip("matrix comparison", "python-qrcode unavailable")
                return
            if ref == mine:
                matched = True
                break
        compared += 1
        if not matched:
            mismatches.append((text[:30], version))
    check(f"{compared} random payloads match some reference mask",
          not mismatches, str(mismatches[:3]))


def test_qr_pad_codewords() -> None:
    """Pin the pad sequence that was wrong.

    The data codewords for a payload are mode, length, bytes, terminator, then
    0xEC 0x11 alternating. The bug was starting on 0x11 whenever the real
    codeword count was odd, which is half of all inputs.
    """
    print("QR: pad codewords start on 0xEC")
    wrong = []
    for length in range(1, 12):
        codewords = qr._data_codewords(b"A" * length, 1)
        pads = codewords[-(16 - (2 + length)):]
        for i, value in enumerate(pads):
            expected = 0xEC if i % 2 == 0 else 0x11
            if value != expected:
                wrong.append((length, i, hex(value), hex(expected)))
    check("pad sequence is 0xEC, 0x11, ... for every length",
          not wrong, str(wrong[:3]))


def test_qr_svg() -> None:
    print("QR: SVG output decodes and stays a reasonable size")
    import re
    detector = _detector()
    # Fixed, not a fresh secret. This was the last caller still generating a
    # random payload, which made the suite red about once every 38 runs:
    # OpenCV's decoder cannot read ~2.6% of codes that are provably correct
    # (measured: 13 of 500, every one of them module-for-module identical to
    # python-qrcode). Random payloads are covered by the matrix comparison,
    # where the judge is a reference implementation and not a decoder.
    fixed_secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    uri = totp.provisioning_uri(fixed_secret, "liang")
    svg = qr.to_svg(uri)
    check("declares the svg namespace", svg.startswith("<svg xmlns="), svg[:40])
    # Exactly one URL, and it is the namespace declaration. An enrolment page
    # may be opened by a phone that is not on this network, so an <img> or a
    # font pointing at a CDN would simply not render.
    check("no external references", svg.count("http") == 1,
          f'{svg.count("http")} URL(s) in the document')
    check("no <img> or <use>", "<img" not in svg and "<use" not in svg)
    check("reasonable size", len(svg) < 20_000, f"{len(svg)} bytes")

    import numpy as np
    total = int(re.search(r'width="(\d+)"', svg).group(1))
    image = np.ones((total, total), dtype=np.uint8) * 255
    path = re.search(r'<path fill="[^"]*" d="([^"]*)"', svg)
    for x, y, w, h, _ in re.findall(r'M(\d+) (\d+)h(\d+)v(\d+)h-(\d+)z',
                                    path.group(1)):
        image[int(y):int(y) + int(h), int(x):int(x) + int(w)] = 0

    # The decisive check, and it needs no decoder: what the SVG draws must be
    # exactly the matrix the encoder produced. Crop the quiet zone, undo the
    # scale, and compare module for module. `qr.encode` is itself verified
    # against python-qrcode above, so this chains to an independent
    # implementation without depending on any decoder's mood.
    scale = qr.DEFAULT_SCALE
    border = qr.DEFAULT_BORDER * scale
    drawn = image[border:total - border, border:total - border]
    drawn = drawn.reshape(len(qr.encode(uri)), scale,
                          len(qr.encode(uri)), scale).mean(axis=(1, 3))
    # Dark pixels are 0 in the bitmap and 1 in the matrix.
    check("SVG 畫出來的模組與編碼器產生的矩陣一致",
          [[1 if v < 128 else 0 for v in row] for row in drawn]
          == qr.encode(uri),
          f"image {total}px, scale {scale}")

    if detector is None:
        return
    decoded, _, _ = detector.detectAndDecode(image)
    if decoded != uri:
        # OpenCV cannot read a few percent of valid codes -- measured at 2.6%,
        # every one of them module-for-module identical to python-qrcode. The
        # pixel comparison above is the real verdict; this is reported.
        skip("OpenCV 讀得出來", f"OpenCV could not read it (got {decoded[:20]!r})")
        return
    check("OpenCV 讀得出來", decoded == uri, f"got {decoded[:40]!r}")


def main() -> int:
    tests = (test_rfc_vectors, test_replay_and_skew, test_secret_shapes,
             test_backup_codes, test_provisioning_uri,
             test_qr_pad_codewords, test_qr_roundtrip,
             test_qr_matches_reference, test_qr_svg)
    for test in tests:
        test()
        print()
    if SKIPPED:
        print(f"{len(SKIPPED)} check(s) skipped on this machine:")
        for name in SKIPPED:
            print(f"  - {name}")
        print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) failed:")
        for name in FAILURES:
            print(f"  - {name}")
        return 1
    print("all checks passed" + (" (with skips)" if SKIPPED else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
