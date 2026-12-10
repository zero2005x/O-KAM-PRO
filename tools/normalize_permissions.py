#!/usr/bin/env python3
"""Normalize file permissions across the project after the Windows migration.

Context
-------
This project lived on Windows/NTFS, which stores no Unix mode bits. Reading it
back through the WSL2 9p mount surfaced every entry as 0777 -- group- and
world-writable, and with the executable bit set on things like README.md.

For most of the tree there is no authoritative record of the original modes:
NTFS never had them. So this script does not *restore* anything -- it
*reconstructs* a sane Linux policy, and is documented as such.

The one exception is `research/firmware/rootfs_extract/`, whose real modes are
recoverable from the vendor cpio archive. Those entries are protected here and
handled by `research/firmware/restore_rootfs_modes.py` instead. Protection is
per-path, not per-subtree, so that files a researcher later dropped into that
directory (for example `enc_strings.txt`, which is not in the archive) are
still normalized rather than being left at 0777.

Policy
------
  directories         0755
  regular files       0644
  executables         0755   (ELF image, shebang line, *.sh/*.py, or a bundled
                               toolchain binary such as gradlew)
  secrets             0600   (private keys, keystores, credential configs)
  private/ trees      0700 / 0600
  .git internals      0755 dirs, 0755 hooks, 0644 otherwise

Symlinks are left alone: Linux ignores symlink permission bits, and chmod on a
symlink follows it to the target.

Usage:
    python3 tools/normalize_permissions.py --dry-run
    python3 tools/normalize_permissions.py
"""
from __future__ import annotations

import argparse
import os
import stat
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_CPIO = PROJECT_ROOT / "research" / "firmware" / "rootfs_decomp.bin"
CPIO_TREE = PROJECT_ROOT / "research" / "firmware" / "rootfs_extract"

# Not descended into at all.
SKIP_DIRS = {
    ".venv-frida",
    "node_modules",
}

# Note: .bin is deliberately absent -- the firmware/kernel/rootfs dumps in
# research/firmware/ use that suffix but are data, not programs. Genuine
# executables are caught by the ELF/shebang checks regardless of extension.
EXEC_SUFFIXES = {".sh", ".bash", ".run", ".py"}

# Files that are executable despite having no shebang / no .sh suffix.
EXEC_NAMES = {"gradlew", "configure", "mvnw"}

# Directories whose contents are bundled toolchain binaries.
EXEC_DIR_NAMES = {"bin", "sbin"}

# --- secret detection -------------------------------------------------------
# Exact names that are always credentials.
SECRET_NAMES = {".env", "id_rsa", "id_ed25519", ".netrc", ".pgpass"}
# Extensions that are always credentials.
SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".ppk"}

# Extensions that are source code, resources or build output. A filename
# containing "password" here is a symbol or an asset, not a credential --
# e.g. the decompiled `PasswordToggleEndIconDelegate.java` or the drawable
# `dialog_wrong_password_ed_bg.9.png`.
NON_SECRET_SUFFIXES = {
    ".java", ".kt", ".kts", ".smali", ".class", ".dex", ".jar", ".aar",
    ".c", ".h", ".cc", ".cpp", ".hpp", ".rs", ".go", ".cs",
    ".js", ".mjs", ".ts", ".jsx", ".tsx", ".vue", ".html", ".css", ".scss",
    ".md", ".rst", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico",
    ".py", ".sh", ".bash", ".bat", ".ps1", ".zip", ".gz", ".tar", ".img",
}

# Templates ship no live secrets.
TEMPLATE_SUFFIXES = {".example", ".sample", ".template", ".dist", ".tmpl"}

# Marker words are only meaningful in configuration-shaped files.
CONFIG_SUFFIXES = {
    "", ".json", ".yaml", ".yml", ".ini", ".conf", ".cfg", ".properties",
    ".toml", ".env", ".rc", ".txt",
}
SECRET_MARKERS = ("secret", "password", "passwd", "credential", "creds", "apikey", "api_key")


def read_head(path: Path, n: int = 512) -> bytes:
    try:
        with path.open("rb") as fh:
            return fh.read(n)
    except OSError:
        return b""


def looks_executable(path: Path, rel: Path) -> tuple[bool, str]:
    """Return (is_executable, reason)."""
    if path.name in EXEC_NAMES:
        return True, "known-tool"

    head = read_head(path)
    if head.startswith(b"\x7fELF"):
        return True, "elf"
    if head.startswith(b"#!"):
        return True, "shebang"
    if head[:2] == b"MZ":
        # A Windows PE binary. It cannot run here, but it was executable in its
        # original environment and the bit is harmless to preserve.
        return True, "pe"

    if path.suffix.lower() in EXEC_SUFFIXES:
        return True, "suffix"

    if any(part in EXEC_DIR_NAMES for part in rel.parts[:-1]):
        return True, "bin-dir"

    return False, ""


def looks_secret(path: Path) -> bool:
    name = path.name.lower()
    suffix = path.suffix.lower()

    # A template documents which secrets to create; it contains none.
    if suffix in TEMPLATE_SUFFIXES:
        return False

    if name in SECRET_NAMES or suffix in SECRET_SUFFIXES:
        return True

    # Never guess from a marker word on source code or an asset.
    if suffix in NON_SECRET_SUFFIXES:
        return False

    if suffix in CONFIG_SUFFIXES:
        return any(marker in name for marker in SECRET_MARKERS)

    return False


def desired_mode(path: Path, rel: Path) -> tuple[int, str]:
    # Nested git repositories (research/ingenic-t31-sdk, research/reference/...)
    # arrived with their .git internals world-writable. git only depends on a
    # few of these bits, but 0777 on a hook is a real hazard, so apply a
    # git-appropriate policy here instead of skipping the tree.
    if ".git" in rel.parts:
        if path.is_dir():
            return 0o755, "git-dir"
        if "hooks" in rel.parts and not path.name.endswith(".sample"):
            return 0o755, "git-hook"
        return 0o644, "git-file"

    # The project README designates research/private/ for captured device data
    # and personal configuration. Treat that intent literally.
    if "private" in rel.parts:
        if path.is_dir():
            return 0o700, "private-dir"
        return 0o600, "private-file"

    if path.is_dir():
        return 0o755, "dir"
    if looks_secret(path):
        return 0o600, "secret"
    is_exec, reason = looks_executable(path, rel)
    if is_exec:
        return 0o755, reason
    return 0o644, "file"


def load_authoritative(cpio: Path, tree: Path) -> set[Path]:
    """Paths whose modes are authoritative from the vendor cpio archive."""
    if not cpio.is_file() or not tree.is_dir():
        return set()

    sys.path.insert(0, str(cpio.parent))
    try:
        from restore_rootfs_modes import iter_cpio
    except ImportError as exc:  # pragma: no cover
        print(f"warning: cannot import cpio reader ({exc}); "
              f"no cpio paths will be protected", file=sys.stderr)
        return set()

    protected: set[Path] = set()
    for name, _mode, _size in iter_cpio(cpio):
        rel = "" if name in (".", "./") else name
        protected.add((tree / rel).resolve() if rel else tree.resolve())
    return protected


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=PROJECT_ROOT)
    ap.add_argument("--cpio", type=Path, default=DEFAULT_CPIO)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verbose", action="store_true",
                    help="list every change, not just a summary")
    args = ap.parse_args()

    root = args.root.resolve()
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2

    authoritative = load_authoritative(args.cpio, CPIO_TREE)

    counts: dict[str, int] = {}
    changed = 0
    unchanged = 0
    protected = 0
    symlinks = 0
    errors = 0

    for dirpath, dirnames, filenames in os.walk(root, topdown=True):
        here = Path(dirpath)
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]

        for name in list(dirnames) + filenames:
            p = here / name
            rel = p.relative_to(root)

            if p.resolve() in authoritative:
                protected += 1
                continue

            if p.is_symlink():
                symlinks += 1
                continue

            try:
                want, reason = desired_mode(p, rel)
                have = stat.S_IMODE(p.stat().st_mode)
            except OSError as exc:
                print(f"STATFAIL {rel}: {exc}", file=sys.stderr)
                errors += 1
                continue

            counts[reason] = counts.get(reason, 0) + 1

            if have == want:
                unchanged += 1
                continue

            changed += 1
            if args.verbose:
                print(f"  {have:04o} -> {want:04o}  [{reason}] {rel}")
            if not args.dry_run:
                try:
                    os.chmod(p, want)
                except OSError as exc:
                    print(f"CHMODFAIL {rel}: {exc}", file=sys.stderr)
                    errors += 1

    verb = "would change" if args.dry_run else "changed"
    print(f"root              : {root}")
    print(f"modes {verb:<10}: {changed}")
    print(f"already correct   : {unchanged}")
    print(f"cpio-protected    : {protected}")
    print(f"symlinks skipped  : {symlinks}")
    print(f"errors            : {errors}")
    print("\nclassification:")
    for reason, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {reason:<12} {n}")

    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
