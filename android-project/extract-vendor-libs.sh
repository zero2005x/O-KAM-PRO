#!/usr/bin/env bash
# Extract proprietary vendor P2P native libraries from a user-supplied official
# O-KAM Pro APK (com.okampro.oksmart v3.0.35, versionCode 79) and verify their
# SHA-256 digests before copying them into jniLibs/arm64-v8a/.
#
# This repository does not redistribute vendor binaries. Obtain the APK from
# your own device or authorized installation before building an installable APK.
#
# Usage:
#   ./extract-vendor-libs.sh /path/to/com.okampro.oksmart-3.0.35.apk
#   ./extract-vendor-libs.sh --allow-different-version /path/to/other.apk

set -euo pipefail

ALLOW_DIFF=0
APK_PATH=""

for arg in "$@"; do
    case "$arg" in
        --allow-different-version) ALLOW_DIFF=1 ;;
        -h|--help)
            sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *)
            if [[ -n "$APK_PATH" ]]; then
                echo "Error: unexpected extra argument: $arg" >&2
                exit 2
            fi
            APK_PATH="$arg"
            ;;
    esac
done

if [[ -z "$APK_PATH" ]]; then
    echo "Usage: $0 [--allow-different-version] /path/to/com.okampro.oksmart.apk" >&2
    exit 2
fi

if [[ ! -f "$APK_PATH" ]]; then
    echo "Error: APK not found: $APK_PATH" >&2
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT_DIR="$SCRIPT_DIR/app/src/main/jniLibs/arm64-v8a"
mkdir -p "$OUT_DIR"

# Known-good SHA-256 digests from com.okampro.oksmart v3.0.35 (versionCode 79)
declare -A EXPECTED_SHA256=(
    ["libOKSMARTPPCS.so"]="dbff789940b9c2fbe8bf8077bfa2436a2c158410b5479bb7a968863e12d48c73"
    ["libOKSMARTJIAMI.so"]="cdf82e661be8e0946c422900b8dbd9943605c02f425e6b1a7a0565e141eca6ab"
    ["libOKSMARTSHENGYIN.so"]="08ae456e73995e0ca54dfc9afd37462b4a07e0dfb099f493a5fccadffe7c5687"
    ["libvp_log.so"]="fd31339444eb72588daf55c7c97c71945d366bb932720b7ef2d7a9a24866e72f"
)

LIBS=(
    "libOKSMARTPPCS.so"
    "libOKSMARTJIAMI.so"
    "libOKSMARTSHENGYIN.so"
    "libvp_log.so"
)

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

python3 - "$APK_PATH" "$TMP_DIR" "${LIBS[@]}" <<'PY'
import sys, zipfile
from pathlib import Path

apk_path = Path(sys.argv[1])
tmp_dir = Path(sys.argv[2])
libs = sys.argv[3:]

with zipfile.ZipFile(apk_path, "r") as zf:
    names = set(zf.namelist())
    for lib in libs:
        member = f"lib/arm64-v8a/{lib}"
        if member not in names:
            sys.exit(f"Error: {member} not found in {apk_path}. Is this an arm64-v8a APK (or split_config.arm64_v8a.apk)?")
        (tmp_dir / lib).write_bytes(zf.read(member))
PY

MISMATCH=0
for lib in "${LIBS[@]}"; do
    actual="$(sha256sum "$TMP_DIR/$lib" | awk '{print $1}')"
    expected="${EXPECTED_SHA256[$lib]}"
    if [[ "$actual" != "$expected" ]]; then
        echo "SHA-256 mismatch for $lib:" >&2
        echo "  expected (v3.0.35): $expected" >&2
        echo "  actual:             $actual" >&2
        MISMATCH=1
    else
        echo "OK  $lib  ($actual)"
    fi
done

if [[ "$MISMATCH" -ne 0 && "$ALLOW_DIFF" -ne 1 ]]; then
    echo "" >&2
    echo "Refusing to install mismatched libraries." >&2
    echo "Use --allow-different-version only if you intentionally want to test another build." >&2
    exit 1
fi

for lib in "${LIBS[@]}"; do
    cp -f "$TMP_DIR/$lib" "$OUT_DIR/$lib"
done

echo ""
echo "Installed ${#LIBS[@]} vendor native libraries into:"
echo "  $OUT_DIR"
