#!/usr/bin/env python3
"""Patch a single file inside the camera's rootfs cpio, leaving everything else byte-identical.

Why patch instead of rebuild
----------------------------
The obvious approach -- repack `rootfs_extract/` with `cpio -o` -- does not work
here, and the reason is worth writing down. The tree was extracted through a 9p
mount (`/mnt/c`), where every file is 0777 and mtimes are the extraction time,
not the original. `restore_rootfs_modes.py` and `verify_rootfs_symlinks.py` in
this directory exist because of exactly that damage. A rebuilt cpio would carry
wrong modes, wrong mtimes, wrong inode numbers and a different entry order --
and every one of those is a difference between our image and the vendor's.

Patching the original archive sidesteps all of it: the original header bytes for
every untouched entry are copied through verbatim, so the only bytes that differ
are the ones deliberately changed. That also makes the verification meaningful
-- `--verify` reconstructs the archive with no changes and requires it to be
byte-identical to the input, which fails loudly if the parser is wrong.

newc format
-----------
Each entry is `070701` + 13 eight-digit hex fields (110 bytes total), then the
name, then NUL padding to 4 bytes, then the data padded to 4 bytes. The last
entry is named `TRAILER!!!` and has no data.

Usage
-----
    # gate: the parser must be able to reproduce the archive exactly
    ./cpio_patch.py rootfs.cpio --verify

    # list entries
    ./cpio_patch.py rootfs.cpio --list

    # replace one file, in place
    ./cpio_patch.py rootfs.cpio --replace etc/init.d/rcS --with new_rcS \\
        --out rootfs_patched.cpio

    # add a new file (appended before TRAILER!!!)
    ./cpio_patch.py rootfs.cpio --add etc/rc.local --from local.txt \\
        --mode 0100755 --out rootfs_patched.cpio
"""
import argparse
import sys

MAGIC = b"070701"
HDR = 110
#: newc header field order.
FIELDS = ("ino", "mode", "uid", "gid", "nlink", "mtime", "filesize",
          "devmajor", "devminor", "rdevmajor", "rdevminor", "namesize", "check")
TRAILER = "TRAILER!!!"


def align4(n: int) -> int:
    return (n + 3) & ~3


class Entry:
    __slots__ = ("name", "fields", "data", "raw_header")

    def __init__(self, name, fields, data, raw_header):
        self.name = name
        self.fields = fields          # dict, ints
        self.data = data              # bytes (empty for the trailer)
        self.raw_header = raw_header  # the original 110 bytes, for verbatim copy

    @property
    def mode(self) -> int:
        return self.fields["mode"]

    def is_dir(self) -> bool:
        return (self.mode & 0o170000) == 0o040000

    def is_symlink(self) -> bool:
        return (self.mode & 0o170000) == 0o120000

    def header(self) -> bytes:
        """Rebuild the header from `fields` (used for new/changed entries)."""
        vals = [self.fields[k] for k in FIELDS[:-1]]
        # namesize must match the name we are about to write
        vals[FIELDS.index("namesize") - 0] = len(self.name) + 1
        vals = []
        for k in FIELDS:
            if k == "namesize":
                vals.append(len(self.name) + 1)
            else:
                vals.append(self.fields[k])
        body = "".join(f"{v:08x}" for v in vals).encode()
        if len(body) != 104:
            raise AssertionError(f"header body is {len(body)} bytes, expected 104")
        return MAGIC + body

    def serialize(self, *, verbatim: bool) -> bytes:
        hdr = self.raw_header if (verbatim and self.raw_header) else self.header()
        out = bytearray(hdr)
        out += self.name.encode("latin1") + b"\x00"
        out += b"\x00" * (align4(len(out)) - len(out))
        if self.data:
            out += self.data
            out += b"\x00" * (align4(len(self.data)) - len(self.data))
        return bytes(out)


def parse(buf: bytes) -> list[Entry]:
    entries: list[Entry] = []
    off = 0
    while off + HDR <= len(buf):
        if buf[off:off + 6] != MAGIC:
            raise ValueError(f"entry at 0x{off:x} is not newc: {buf[off:off+16]!r}")
        raw = buf[off:off + HDR]
        fields = {}
        for i, key in enumerate(FIELDS):
            fields[key] = int(raw[6 + i * 8: 6 + (i + 1) * 8], 16)
        ns = fields["namesize"]
        if ns < 1 or ns > 4096:
            raise ValueError(f"implausible namesize {ns} at 0x{off:x}")
        name = buf[off + HDR: off + HDR + ns - 1].decode("latin1")
        data_off = off + align4(HDR + ns)
        size = fields["filesize"]
        data = buf[data_off: data_off + size]
        if len(data) != size:
            raise ValueError(f"truncated data for {name!r} at 0x{off:x}")
        entries.append(Entry(name, fields, data, raw))
        off = data_off + align4(size)
        if name == TRAILER:
            break
    return entries


#: cpio writes archives in 512-byte blocks; the vendor image is padded to it
#: (9,594,880 = 18,740 x 512). Omitting the tail padding is what made the first
#: --verify run come up 288 bytes short.
BLOCK = 512


def build(entries: list[Entry], verbatim: bool = True,
          block: int = BLOCK, pad_to: int | None = None) -> bytes:
    body = b"".join(e.serialize(verbatim=verbatim) for e in entries)
    target = pad_to if pad_to is not None else align4_block(len(body), block)
    if target < len(body):
        raise ValueError(f"pad_to {target} is smaller than the archive {len(body)}")
    return body + b"\x00" * (target - len(body))


def align4_block(n: int, block: int) -> int:
    return ((n + block - 1) // block) * block


def find(entries, name):
    for i, e in enumerate(entries):
        if e.name == name or e.name == "./" + name:
            return i, e
    raise KeyError(name)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cpio")
    ap.add_argument("--verify", action="store_true",
                    help="rebuild with no changes; must be byte-identical")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--replace", metavar="NAME")
    ap.add_argument("--add", metavar="NAME")
    ap.add_argument("--with", dest="with_file", metavar="FILE")
    ap.add_argument("--from", dest="from_file", metavar="FILE")
    ap.add_argument("--mode", default="0100755")
    ap.add_argument("--out")
    a = ap.parse_args()

    buf = open(a.cpio, "rb").read()
    entries = parse(buf)
    print(f"  parsed {len(entries)} entries from {a.cpio} ({len(buf):,} bytes)")

    if a.list:
        for e in entries:
            kind = "d" if e.is_dir() else ("l" if e.is_symlink() else "-")
            extra = ""
            if e.is_symlink():
                extra = " -> " + e.data.decode("latin1")
            print(f"    {kind} {e.mode & 0o7777:04o} {e.fields['filesize']:>8} "
                  f"{e.name}{extra}")
        return 0

    if a.verify:
        out = build(entries, verbatim=True)
        if out == buf:
            print(f"  PASS  rebuilt {len(out):,} bytes == original, byte for byte")
            return 0
        print(f"  FAIL  rebuilt {len(out):,} bytes != original {len(buf):,}")
        for i in range(min(len(out), len(buf))):
            if out[i] != buf[i]:
                print(f"        first difference at 0x{i:x}: "
                      f"{buf[i]:02x} -> {out[i]:02x}")
                break
        return 1

    if a.replace:
        i, e = find(entries, a.replace)
        new = open(a.with_file, "rb").read()
        print(f"  replacing {e.name!r}: {e.fields['filesize']:,} -> {len(new):,} bytes")
        e.data = new
        e.fields["filesize"] = len(new)
        e.raw_header = None            # header must be regenerated (size changed)

    if a.add:
        new = open(a.from_file, "rb").read()
        mode = int(a.mode, 8)
        trailer_i = next(i for i, e in enumerate(entries) if e.name == TRAILER)
        # inode numbers in the original are large and sequential; take the next
        # free one after the highest in use so nothing collides.
        ino = max(e.fields["ino"] for e in entries) + 1
        mtime = entries[trailer_i - 1].fields["mtime"]
        e = Entry(a.add, {"ino": ino, "mode": mode, "uid": 0, "gid": 0, "nlink": 1,
                          "mtime": mtime, "filesize": len(new), "devmajor": 0,
                          "devminor": 0, "rdevmajor": 0, "rdevminor": 0,
                          "namesize": len(a.add) + 1, "check": 0}, new, None)
        entries.insert(trailer_i, e)
        print(f"  adding {a.add!r} ({len(new):,} bytes, mode {oct(mode)}) ino={ino}")

    out = build(entries, verbatim=True)
    print(f"  new archive: {len(out):,} bytes ({len(out) - len(buf):+,})")
    if a.out:
        open(a.out, "wb").write(out)
        print(f"  wrote {a.out}")
        # Re-parse our own output: a patch that cannot be read back is not a patch.
        again = parse(out)
        print(f"  re-parsed {len(again)} entries from the output")
        for e2 in again:
            if e2.name == (a.add or a.replace):
                print(f"    {e2.name}: {e2.fields['filesize']:,} bytes, "
                      f"mode {oct(e2.mode)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
