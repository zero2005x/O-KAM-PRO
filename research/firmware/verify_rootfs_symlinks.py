#!/usr/bin/env python3
"""Verify every symlink in rootfs_extract against the vendor cpio archive.

The question this answers: were any of the symlinks damaged by the Windows ->
Linux migration, or were they already like that in the firmware?

The cpio archive (`rootfs_decomp.bin`) is the authoritative record of what the
vendor actually shipped, including every link target. This script compares the
extracted tree against it, then classifies each link by whether it can possibly
resolve on a normal Linux host:

  ok         target chain terminates at a real file inside rootfs_extract
  absolute   target is an absolute device path (/addfs, /system, /tmp, ...).
             Such a link CANNOT resolve on a Kali host by design -- it only
             makes sense inside the running camera, where those paths are
             separate mounts. Not damage.
  dangling   relative target that does not exist in the tree, and the vendor
             shipped it that way too. An upstream packaging defect.

Usage:
    python3 verify_rootfs_symlinks.py                # console summary
    python3 verify_rootfs_symlinks.py --markdown     # full markdown report
"""
from __future__ import annotations

import argparse
import os
import posixpath
import stat
import sys
from pathlib import Path

from restore_rootfs_modes import iter_cpio

HERE = Path(__file__).resolve().parent
DEFAULT_ARCHIVE = HERE / "rootfs_decomp.bin"
DEFAULT_TARGET = HERE / "rootfs_extract"


def resolve_chain(root: Path, rel: str, max_hops: int = 40):
    """Follow a symlink chain.

    Returns (verdict, final_rel, final_target, hops) where verdict is one of
    'ok', 'absolute', 'dangling', 'loop'.
    """
    cur = rel
    hops = 0
    while hops < max_hops:
        hops += 1
        link = root / cur
        try:
            target = os.readlink(link)
        except OSError:
            return "dangling", cur, None, hops

        if target.startswith("/"):
            # Absolute device path: meaningful only inside the running camera.
            return "absolute", cur, target, hops

        nxt = posixpath.normpath(posixpath.join(posixpath.dirname(cur), target))
        if nxt.startswith(".."):
            return "dangling", cur, target, hops

        nxt_abs = root / nxt
        if not nxt_abs.exists() and not nxt_abs.is_symlink():
            return "dangling", cur, target, hops
        if nxt_abs.is_symlink():
            cur = nxt
            continue
        return "ok", nxt, target, hops
    return "loop", cur, None, hops


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    ap.add_argument("--target", type=Path, default=DEFAULT_TARGET)
    ap.add_argument("--markdown", action="store_true")
    args = ap.parse_args()

    root = args.target.resolve()
    if not root.is_dir():
        print(f"error: missing tree: {root}", file=sys.stderr)
        return 2

    archive_links: dict[str, str] = {}
    for name, mode, _size in iter_cpio(args.archive):
        if stat.S_IFMT(mode) == stat.S_IFLNK:
            link = root / name
            try:
                archive_links[name] = os.readlink(link)
            except OSError:
                archive_links[name] = "<unreadable>"

    on_disk = {
        str(p.relative_to(root))
        for p in root.rglob("*")
        if p.is_symlink()
    }

    missing = sorted(set(archive_links) - on_disk)
    extra = sorted(on_disk - set(archive_links))
    mismatched = []

    results = {"ok": [], "absolute": [], "dangling": [], "loop": []}
    for name in sorted(archive_links):
        verdict, final_rel, final_target, hops = resolve_chain(root, name)
        results[verdict].append((name, archive_links[name], final_rel, hops))

        disk_target = None
        try:
            disk_target = os.readlink(root / name)
        except OSError:
            pass
        if disk_target != archive_links[name]:
            mismatched.append((name, archive_links[name], disk_target))

    if args.markdown:
        print("# rootfs_extract symlink verification\n")
        print(f"- Archive : `{args.archive.name}`")
        print(f"- Tree    : `{args.target.name}/`")
        print(f"- Links in archive : {len(archive_links)}")
        print(f"- Links on disk    : {len(on_disk)}")
        print(f"- Missing          : {len(missing)}")
        print(f"- Extra            : {len(extra)}")
        print(f"- Target mismatches: {len(mismatched)}\n")

        print("## Classification\n")
        print("| Verdict | Count | Meaning |")
        print("| --- | --- | --- |")
        print(f"| `ok` | {len(results['ok'])} | resolves inside the extracted tree |")
        print(f"| `absolute` | {len(results['absolute'])} | absolute device path, out-of-partition by design |")
        print(f"| `dangling` | {len(results['dangling'])} | relative target the vendor also shipped missing |")
        print(f"| `loop` | {len(results['loop'])} | symlink cycle |")

        for verdict in ("absolute", "dangling", "loop"):
            items = results[verdict]
            if not items:
                continue
            print(f"\n## {verdict} ({len(items)})\n")
            print("| Path | Target |")
            print("| --- | --- |")
            for name, target, _final, _hops in items:
                print(f"| `{name}` | `{target}` |")
    else:
        print(f"archive links      : {len(archive_links)}")
        print(f"on disk            : {len(on_disk)}")
        print(f"missing            : {len(missing)}")
        print(f"extra              : {len(extra)}")
        print(f"target mismatches  : {len(mismatched)}")
        print("\nclassification:")
        for verdict in ("ok", "absolute", "dangling", "loop"):
            print(f"  {verdict:<10} {len(results[verdict])}")
        if missing:
            print("\nMISSING:")
            for n in missing:
                print(f"  {n}")
        if extra:
            print("\nEXTRA:")
            for n in extra:
                print(f"  {n}")
        if mismatched:
            print("\nMISMATCHED:")
            for n, want, got in mismatched:
                print(f"  {n}: archive={want} disk={got}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
