#!/usr/bin/env python3
"""Restore original Unix permission bits onto rootfs_extract from the vendor cpio.

Why this exists
---------------
`rootfs_decomp.bin` is the authoritative `newc` (SVR4, magic 070701) cpio archive
of the camera rootfs partition. cpio records st_mode for every entry, so the
permission bits are recoverable exactly -- they do not have to be guessed.

The extraction tree `rootfs_extract/` was produced on Windows/NTFS, which has no
Unix mode bits. Reading it back through the WSL2 9p mount surfaced every entry as
0777. This script re-applies the real modes from the archive.

Device nodes cannot be restored without CAP_MKNOD (root); they are reported but
skipped. Symlinks are always 0777 by convention and are left untouched.

Usage:
    python3 restore_rootfs_modes.py --dry-run   # report only
    python3 restore_rootfs_modes.py             # apply
"""
from __future__ import annotations

import argparse
import os
import stat
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_ARCHIVE = HERE / "rootfs_decomp.bin"
DEFAULT_TARGET = HERE / "rootfs_extract"

MAGIC = b"070701"
# newc header: 6-byte magic + 13 fields of 8 ASCII hex digits each.
HDR_LEN = 6 + 13 * 8
FIELD_NAMES = ("ino", "mode", "uid", "gid", "nlink", "mtime", "filesize",
               "devmajor", "devminor", "rdevmajor", "rdevminor", "namesize",
               "check")


def iter_cpio(path: Path):
    """Yield (name, mode, filesize) for every entry in a newc cpio archive.

    The newc header stores all 13 numeric fields as 8-character ASCII
    hexadecimal, not as native binary integers -- parsing them as binary
    silently produces garbage, so they are decoded as text here.
    """
    data = path.read_bytes()
    off = 0
    while off + HDR_LEN <= len(data):
        if data[off:off + 6] != MAGIC:
            if data[off:].strip(b"\x00") == b"":
                break
            raise ValueError(f"bad magic at offset {off}: {data[off:off + 6]!r}")

        header = data[off:off + HDR_LEN]
        fields = {}
        for i, key in enumerate(FIELD_NAMES):
            chunk = header[6 + i * 8:6 + (i + 1) * 8]
            try:
                fields[key] = int(chunk, 16)
            except ValueError as exc:
                raise ValueError(
                    f"bad hex field {key!r}={chunk!r} at offset {off}") from exc

        mode = fields["mode"]
        filesize = fields["filesize"]
        namesize = fields["namesize"]

        name_off = off + HDR_LEN
        raw_name = data[name_off:name_off + namesize]
        if len(raw_name) != namesize:
            raise ValueError(f"truncated name at offset {off}")
        name = raw_name.split(b"\x00", 1)[0].decode("utf-8", "surrogateescape")

        if name == "TRAILER!!!":
            break

        yield name, mode, filesize

        # Header+name and the data blob are each padded to a 4-byte boundary.
        off = name_off + namesize
        off += (-off) % 4
        off += filesize
        off += (-off) % 4


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--target", type=Path, default=DEFAULT_TARGET)
    ap.add_argument("--dry-run", action="store_true",
                    help="report what would change without touching anything")
    args = ap.parse_args()

    if not args.archive.is_file():
        print(f"error: archive not found: {args.archive}", file=sys.stderr)
        return 2
    if not args.target.is_dir():
        print(f"error: target tree not found: {args.target}", file=sys.stderr)
        return 2

    roots = args.target.resolve()
    changed = unchanged = missing = skipped_dev = 0
    changes: list[tuple[str, str, str]] = []

    for name, mode, _size in iter_cpio(args.archive):
        rel = "" if name in (".", "./") else name
        dest = roots / rel if rel else roots

        kind = stat.S_IFMT(mode)
        if kind in (stat.S_IFCHR, stat.S_IFBLK, stat.S_IFIFO, stat.S_IFSOCK):
            skipped_dev += 1
            continue

        if not dest.exists() and not dest.is_symlink():
            missing += 1
            print(f"MISSING  {name}", file=sys.stderr)
            continue

        # Symlinks: mode is 0777 on Linux by convention; nothing to restore.
        if dest.is_symlink() or kind == stat.S_IFLNK:
            unchanged += 1
            continue

        want = stat.S_IMODE(mode)
        try:
            have = stat.S_IMODE(dest.stat().st_mode)
        except OSError as exc:
            print(f"STATFAIL {name}: {exc}", file=sys.stderr)
            missing += 1
            continue

        if have == want:
            unchanged += 1
            continue

        changed += 1
        changes.append((name, f"{have:04o}", f"{want:04o}"))
        if not args.dry_run:
            os.chmod(dest, want)

    verb = "would change" if args.dry_run else "changed"
    print(f"archive entries parsed : {changed + unchanged + missing + skipped_dev}")
    print(f"modes {verb:<12}: {changed}")
    print(f"already correct        : {unchanged}")
    print(f"missing from tree      : {missing}")
    print(f"device nodes skipped   : {skipped_dev}  (need root / CAP_MKNOD)")

    if changes:
        print("\n-- mode changes --")
        for name, have, want in changes:
            print(f"  {have} -> {want}  {name}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
