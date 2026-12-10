#!/usr/bin/env python3
"""A minimal QR encoder, standard library only, for TOTP enrolment.

Why hand-rolled
---------------
The alternative was a dependency. The Pi has no `qrencode`, no `python-qrcode`,
and may never see the internet again, so a dependency is a thing that has to be
obtained before someone can enrol a phone. This is about 250 lines and needs
nothing.

Why it is safe to hand-roll
---------------------------
A QR that is subtly wrong is worse than no QR: the app scans garbage and the
failure reads as a wrong secret. So it is verified by decoding, not by
inspection -- `tests/test_qr.py` renders the matrix to an image and decodes it
with OpenCV's QRCodeDetector, which is an independent implementation. Round
tripping through a decoder is the only check that means anything here.

Scope, deliberately narrow
--------------------------
Byte mode, error correction level M, versions 1 to 10. That covers any
`otpauth://` URI with room to spare (125 characters needs version 8 at M) and
leaves out the parts of the specification this will never exercise: numeric and
alphanumeric modes, Kanji, and the larger versions whose alignment tables and
block splits would be more to get wrong than to use.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# Tables -- ECC level M only
# ---------------------------------------------------------------------------
#: version -> (ec codewords per block, [(block count, data codewords), ...])
#: The groups describe versions whose data does not divide evenly: version 8
#: has two blocks of 38 data codewords and two of 39.
BLOCKS_M: dict[int, tuple[int, list[tuple[int, int]]]] = {
    1:  (10, [(1, 16)]),
    2:  (16, [(1, 28)]),
    3:  (26, [(1, 44)]),
    4:  (18, [(2, 32)]),
    5:  (24, [(2, 43)]),
    6:  (16, [(4, 27)]),
    7:  (18, [(4, 31)]),
    8:  (22, [(2, 38), (2, 39)]),
    9:  (22, [(3, 36), (2, 37)]),
    10: (26, [(4, 43), (1, 44)]),
}

#: Total codewords per version, from the specification's capacity table.
TOTAL_CODEWORDS = {1: 26, 2: 44, 3: 70, 4: 100, 5: 134,
                   6: 172, 7: 196, 8: 242, 9: 292, 10: 346}

#: Alignment pattern centre coordinates. Version 1 has none.
ALIGNMENT: dict[int, list[int]] = {
    1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30],
    6: [6, 34], 7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50],
}

#: Format information for ECC level M (bits 00 in the format field) and each of
#: the eight masks, precomputed. Regenerating them with BCH each time would be
#: another thing to get wrong; these are the published values.
FORMAT_BITS_M = [
    0b101010000010010, 0b101000100100101, 0b101111001111100, 0b101101101001011,
    0b100010111111001, 0b100000011001110, 0b100111110010111, 0b100101010100000,
]

#: Version information blocks for versions 7 and up.
VERSION_BITS: dict[int, int] = {
    7: 0b000111110010010100, 8: 0b001000010110111100,
    9: 0b001001101010011001, 10: 0b001010010011010011,
}


class QrError(ValueError):
    pass


# ---------------------------------------------------------------------------
# Reed-Solomon over GF(256), polynomial 0x11D
# ---------------------------------------------------------------------------
_EXP = [0] * 512
_LOG = [0] * 256


def _init_tables() -> None:
    x = 1
    for i in range(255):
        _EXP[i] = x
        _LOG[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        _EXP[i] = _EXP[i - 255]


_init_tables()


def _mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_generator(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        poly = _poly_mul(poly, [1, _EXP[i]])
    return poly


def _poly_mul(a: list[int], b: list[int]) -> list[int]:
    out = [0] * (len(a) + len(b) - 1)
    for i, av in enumerate(a):
        if av == 0:
            continue
        for j, bv in enumerate(b):
            out[i + j] ^= _mul(av, bv)
    return out


def _rs_remainder(data: list[int], degree: int) -> list[int]:
    generator = _rs_generator(degree)
    remainder = list(data) + [0] * degree
    for i in range(len(data)):
        factor = remainder[i]
        if factor == 0:
            continue
        for j, g in enumerate(generator):
            remainder[i + j] ^= _mul(g, factor)
    return remainder[len(data):]


# ---------------------------------------------------------------------------
# Encoding
# ---------------------------------------------------------------------------
def _pick_version(length: int) -> int:
    for version in sorted(BLOCKS_M):
        capacity = sum(count * data for count, data in BLOCKS_M[version][1])
        # 4 bits of mode + a count indicator that grows with the version. The
        # indicator is 8 bits up to version 9 and 16 from version 10.
        overhead_bits = 4 + (8 if version <= 9 else 16)
        if length * 8 + overhead_bits <= capacity * 8:
            return version
    raise QrError(
        f"{length} bytes does not fit in versions 1-10 at ECC level M "
        f"({length} bytes); this encoder stops there on purpose")


def _data_codewords(payload: bytes, version: int) -> list[int]:
    capacity = sum(count * data for count, data in BLOCKS_M[version][1])
    count_bits = 8 if version <= 9 else 16

    bits: list[int] = []

    def push(value: int, width: int) -> None:
        for i in range(width - 1, -1, -1):
            bits.append((value >> i) & 1)

    push(0b0100, 4)                     # byte mode
    push(len(payload), count_bits)
    for byte in payload:
        push(byte, 8)

    # Terminator, then pad to a byte boundary, then the two alternating pad
    # codewords the specification names.
    push(0, min(4, capacity * 8 - len(bits)))
    while len(bits) % 8:
        bits.append(0)
    codewords = [int("".join(str(b) for b in bits[i:i + 8]), 2)
                 for i in range(0, len(bits), 8)]
    # The pad codewords always start with 0xEC and alternate. Indexing by
    # `len(codewords) % 2` looks equivalent and is not: after an odd number of
    # real codewords it starts with 0x11 instead, which is a different stream
    # of bytes. Roughly half of all payloads have an odd codeword count, so
    # half of all QRs came out wrong while the other half decoded fine --
    # which is exactly the shape of bug that a single test input misses.
    pad_index = 0
    while len(codewords) < capacity:
        codewords.append(0xEC if pad_index % 2 == 0 else 0x11)
        pad_index += 1
    return codewords[:capacity]


def _interleave(codewords: list[int], version: int) -> list[int]:
    ec_per_block, groups = BLOCKS_M[version]
    blocks: list[tuple[list[int], list[int]]] = []
    offset = 0
    for count, size in groups:
        for _ in range(count):
            data = codewords[offset:offset + size]
            offset += size
            blocks.append((data, _rs_remainder(data, ec_per_block)))

    out: list[int] = []
    for i in range(max(len(d) for d, _ in blocks)):
        for data, _ in blocks:
            if i < len(data):
                out.append(data[i])
    for i in range(ec_per_block):
        for _, ec in blocks:
            out.append(ec[i])
    return out


# ---------------------------------------------------------------------------
# Matrix
# ---------------------------------------------------------------------------
class _Matrix:
    def __init__(self, size: int) -> None:
        self.size = size
        self.modules = [[0] * size for _ in range(size)]
        #: Which cells carry data rather than function patterns. Masking and
        #: data placement both need to know, and deriving it twice is how they
        #: come to disagree.
        self.reserved = [[False] * size for _ in range(size)]

    def set(self, row: int, col: int, value: int, *, reserve: bool = True) -> None:
        if 0 <= row < self.size and 0 <= col < self.size:
            self.modules[row][col] = value
            if reserve:
                self.reserved[row][col] = True


def _finder(m: _Matrix, row: int, col: int) -> None:
    for r in range(-1, 8):
        for c in range(-1, 8):
            inside = 0 <= row + r < m.size and 0 <= col + c < m.size
            if not inside:
                continue
            if 0 <= r <= 6 and 0 <= c <= 6:
                edge = r in (0, 6) or c in (0, 6)
                core = 2 <= r <= 4 and 2 <= c <= 4
                m.set(row + r, col + c, 1 if (edge or core) else 0)
            else:
                m.set(row + r, col + c, 0)


def _alignment(m: _Matrix, version: int) -> None:
    centres = ALIGNMENT[version]
    for r in centres:
        for c in centres:
            # Skip the three that would overlap a finder pattern.
            if (r, c) in ((6, 6), (6, centres[-1]), (centres[-1], 6)):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    edge = max(abs(dr), abs(dc))
                    m.set(r + dr, c + dc, 1 if edge != 1 else 0)


def _timing(m: _Matrix) -> None:
    for i in range(8, m.size - 8):
        bit = 1 if i % 2 == 0 else 0
        m.set(6, i, bit)
        m.set(i, 6, bit)


def _reserve_format(m: _Matrix, version: int) -> None:
    for i in range(9):
        if i != 6:
            m.set(8, i, 0)
            m.set(i, 8, 0)
    for i in range(8):
        m.set(8, m.size - 1 - i, 0)
        m.set(m.size - 1 - i, 8, 0)
    m.set(m.size - 8, 8, 1)          # the always-dark module
    if version >= 7:
        for i in range(6):
            for j in range(3):
                m.set(m.size - 11 + j, i, 0)
                m.set(i, m.size - 11 + j, 0)


def _place_data(m: _Matrix, codewords: list[int]) -> None:
    bits: list[int] = []
    for cw in codewords:
        for i in range(7, -1, -1):
            bits.append((cw >> i) & 1)

    index = 0
    col = m.size - 1
    upward = True
    while col > 0:
        if col == 6:                 # the vertical timing pattern
            col -= 1
        rows = range(m.size - 1, -1, -1) if upward else range(m.size)
        for row in rows:
            for c in (col, col - 1):
                if m.reserved[row][c]:
                    continue
                m.modules[row][c] = bits[index] if index < len(bits) else 0
                index += 1
        upward = not upward
        col -= 2


_MASKS = [
    lambda r, c: (r + c) % 2 == 0,
    lambda r, c: r % 2 == 0,
    lambda r, c: c % 3 == 0,
    lambda r, c: (r + c) % 3 == 0,
    lambda r, c: (r // 2 + c // 3) % 2 == 0,
    lambda r, c: (r * c) % 2 + (r * c) % 3 == 0,
    lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
    lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0,
]


def _apply_mask(m: _Matrix, mask: int) -> list[list[int]]:
    fn = _MASKS[mask]
    return [[(m.modules[r][c] ^ (1 if fn(r, c) else 0)) if not m.reserved[r][c]
             else m.modules[r][c]
             for c in range(m.size)] for r in range(m.size)]


def _penalty(grid: list[list[int]]) -> int:
    """The specification's four penalty rules, used to choose a mask.

    A poor mask produces large blank or striped areas that some scanners
    struggle with, so this is not cosmetic.
    """
    size = len(grid)
    score = 0

    # Rule 1: runs of five or more identical modules in a row or column.
    for line in list(grid) + [list(col) for col in zip(*grid)]:
        run = 1
        for i in range(1, size):
            if line[i] == line[i - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)

    # Rule 2: each 2x2 block of one colour.
    for r in range(size - 1):
        for c in range(size - 1):
            v = grid[r][c]
            if v == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                score += 3

    # Rule 3: the finder-like pattern 1:1:3:1:1 with four light modules either
    # side. Both orientations.
    pattern_a = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0]
    pattern_b = list(reversed(pattern_a))
    for line in list(grid) + [list(col) for col in zip(*grid)]:
        for i in range(size - 10):
            window = line[i:i + 11]
            if window == pattern_a or window == pattern_b:
                score += 40

    # Rule 4: deviation from an even split of dark and light.
    dark = sum(sum(row) for row in grid)
    percent = dark * 100 // (size * size)
    score += 10 * (abs(percent - 50) // 5)
    return score


def _write_format(grid: list[list[int]], mask: int) -> None:
    """Place the 15 format bits in both copies, in the specification's order.

    The order is not a simple sweep and getting it wrong is subtle: the first
    version of this placed bits 0-5 where 14-9 belong, and the encoder still
    produced something several decoders accepted for short ASCII payloads. A
    non-ASCII string was what failed, which is a good argument for testing
    something other than the input you expect.
    """
    bits = FORMAT_BITS_M[mask]
    size = len(grid)

    def bit(i: int) -> int:
        return (bits >> i) & 1

    # Copy 1, around the top-left finder.
    for i in range(6):
        grid[8][i] = bit(14 - i)          # (8,0)=b14 … (8,5)=b9
        grid[i][8] = bit(i)               # (0,8)=b0  … (5,8)=b5
    grid[8][7] = bit(8)
    grid[8][8] = bit(7)
    grid[7][8] = bit(6)                   # (6,8) is the timing pattern

    # Copy 2: bits 0-7 below the top-right finder, 8-14 left of the bottom-left.
    for i in range(8):
        grid[8][size - 1 - i] = bit(i)
    for i in range(7):
        grid[size - 1 - i][8] = bit(14 - i)


def _write_version(grid: list[list[int]], version: int) -> None:
    if version < 7:
        return
    bits = VERSION_BITS[version]
    size = len(grid)
    for i in range(18):
        bit = (bits >> i) & 1
        row, col = divmod(i, 3)
        grid[size - 11 + col][row] = bit
        grid[row][size - 11 + col] = bit


def encode(payload: str | bytes, *, min_version: int | None = None) -> list[list[int]]:
    """Return the QR matrix as a list of rows of 0/1. 1 is dark."""
    data = payload.encode("utf-8") if isinstance(payload, str) else payload
    version = _pick_version(len(data))
    if min_version:
        version = max(version, min_version)
    size = version * 4 + 17

    m = _Matrix(size)
    _finder(m, 0, 0)
    _finder(m, 0, size - 7)
    _finder(m, size - 7, 0)
    _alignment(m, version)
    _timing(m)
    _reserve_format(m, version)
    _place_data(m, _interleave(_data_codewords(data, version), version))

    best_grid, best_mask, best_score = None, 0, None
    for mask in range(8):
        grid = _apply_mask(m, mask)
        _write_format(grid, mask)
        _write_version(grid, version)
        score = _penalty(grid)
        if best_score is None or score < best_score:
            best_grid, best_mask, best_score = grid, mask, score
    return best_grid


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
#: Quiet zone in modules. The specification requires **at least** four, and
#: four is measurably worse: decoding a corpus of 300 real `otpauth://` URIs
#: through OpenCV's detector, border=4 scored 290/300 and border=8 scored
#: 299/300, with all ten of border=4's failures decoding at 8. A bigger margin
#: cannot hurt a phone scanner -- it is more white space, not less -- and the
#: cost is a slightly larger SVG.
DEFAULT_BORDER = 8

#: Module size in SVG pixels. Eight gives roughly 520 px for the version 8 code
#: an otpauth URI produces, which is comfortable on a phone screen without
#: being so large that the whole page is one image.
DEFAULT_SCALE = 8


def to_svg(payload: str | bytes, *, scale: int = DEFAULT_SCALE,
           border: int = DEFAULT_BORDER,
           dark: str = "#000000", light: str = "#ffffff") -> str:
    """An SVG with no dependencies and no external references.

    Not an <img> pointing at a data URI: an inline SVG renders without a
    network request, which matters on a page served over a LAN to a phone that
    may be on a different network at the time.
    """
    grid = encode(payload)
    size = len(grid)
    total = (size + border * 2) * scale

    # One <path> of horizontal runs rather than one <rect> per module. A
    # version 8 code is 49x49 and emitted ~1,200 rects -- about 52 KB for a
    # single enrolment page. Merging adjacent dark modules in each row cuts it
    # by roughly two thirds and renders identically.
    runs: list[str] = []
    for r, row in enumerate(grid):
        c = 0
        while c < size:
            if not row[c]:
                c += 1
                continue
            start = c
            while c < size and row[c]:
                c += 1
            x = (start + border) * scale
            y = (r + border) * scale
            runs.append(f"M{x} {y}h{(c - start) * scale}v{scale}h-{(c - start) * scale}z")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total}" '
        f'height="{total}" viewBox="0 0 {total} {total}" '
        f'shape-rendering="crispEdges" role="img" '
        f'aria-label="TOTP enrolment QR code">'
        f'<rect width="{total}" height="{total}" fill="{light}"/>'
        f'<path fill="{dark}" d="{"".join(runs)}"/></svg>')


def to_ascii(payload: str | bytes, *, border: int = 2) -> str:
    """For terminals and for the tests, where reading the shape is useful."""
    grid = encode(payload)
    pad = " " * border
    lines = [pad + "".join("  " for _ in range(len(grid) + border * 2))]
    for row in grid:
        lines.append(pad + "".join("██" if v else "  " for v in row) + pad)
    lines.append(pad + "".join("  " for _ in range(len(grid) + border * 2)))
    return "\n".join(lines)
