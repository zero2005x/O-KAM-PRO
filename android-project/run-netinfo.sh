#!/usr/bin/env bash
# netinfo test-mode probe: install, authenticate, run the netinfo activity, dump the log.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# --- ADB client selection -------------------------------------------------
# Under WSL2 a USB phone belongs to Windows: the Windows adb.exe sees it while
# the Linux adb inside the distro does not (measured 2026-09-11 -- adb.exe
# listed two devices, adb listed none). Default to the Windows client via
# interop. Force the native client when the device is instead attached to the
# distro with usbipd-win:
#     ADB=adb ./$(basename "$0")
if [ -z "${ADB:-}" ]; then
  ADB=adb
  if [ -n "${WSL_DISTRO_NAME:-}${WSL_INTEROP:-}" ] \
     || grep -qiE 'microsoft|wsl' /proc/version 2>/dev/null; then
    for _cand in /mnt/c/Users/*/AppData/Local/Android/Sdk/platform-tools/adb.exe \
                 /mnt/c/Android/Sdk/platform-tools/adb.exe \
                 /mnt/c/platform-tools/adb.exe; do
      if [ -f "$_cand" ]; then ADB="$_cand"; break; fi
    done
    unset _cand
  fi
fi

# adb.exe is a Windows binary and cannot resolve Linux paths, so every *local*
# path passed to it is translated first. No-op for the native client.
adbpath() {
  case "$ADB" in
    *.exe) wslpath -w "$1" ;;
    *)     printf '%s\n' "$1" ;;
  esac
}

. "$SCRIPT_DIR/lib/device.sh"
okam_resolve_serial "$ADB" || exit 1
S="$SERIAL"

APK="$PROJECT_ROOT/android-project/app/build/outputs/apk/debug/app-debug.apk"
OUT="$PROJECT_ROOT/research/analysis"
CREDS_FILE="$OUT/.okam_test_creds.json"

PYTHON="$PROJECT_ROOT/.venv-frida/bin/python"
[ -x "$PYTHON" ] || PYTHON="python3"

if [ -f "$CREDS_FILE" ]; then
  CREDS_PARSED="$("$PYTHON" -c 'import json,sys
d = json.load(open(sys.argv[1]))
print(d.get("uid", ""))
print(d.get("pwd", ""))' "$CREDS_FILE")" || true
  CRED_UID="$(printf '%s\n' "$CREDS_PARSED" | sed -n '1p')"
  CRED_PWD="$(printf '%s\n' "$CREDS_PARSED" | sed -n '2p')"
else
  echo "Get-Content: Cannot find path '$CREDS_FILE' because it does not exist." >&2
  CRED_UID=""
  CRED_PWD=""
fi

wait_device() {
  local t="${1:-900}"
  local deadline=$(( SECONDS + t ))
  while (( SECONDS < deadline )); do
    if "$ADB" devices 2>/dev/null | grep -qE "${S}[[:space:]]+device"; then
      return 0
    fi
    "$ADB" reconnect offline >/dev/null 2>&1 || true
    sleep 3
  done
  return 1
}

try_cmd() {
  local desc="$1"; shift
  local n=10
  if [ "${1:-}" = "-n" ]; then n="$2"; shift 2; fi
  local i r rc
  for (( i = 1; i <= n; i++ )); do
    if wait_device; then
      rc=0
      r="$("$@" 2>&1)" || rc=$?
      if ! grep -qE 'device (offline|not found)' <<<"$r"; then
        echo "[ok] $desc"
        if [ -n "$r" ]; then printf '%s\n' "$r"; fi
        return 0
      fi
    fi
    sleep 4
  done
  echo "[FAIL] $desc"
  return 0
}

try_cmd "install" "$ADB" -s "$S" install -r "$(adbpath "$APK")" >/dev/null
try_cmd "stop"    "$ADB" -s "$S" shell am force-stop com.okampro.replace >/dev/null
try_cmd "clear"   "$ADB" -s "$S" logcat -c >/dev/null
try_cmd "launch"  "$ADB" -s "$S" shell am start -n com.okampro.replace/.MainActivity --es uid "$CRED_UID" --es pwd "$CRED_PWD" >/dev/null

for (( i = 0; i < 30; i++ )); do
  sleep 3
  if wait_device 60; then
    if "$ADB" -s "$S" logcat -d -s OKamPro:I 2>&1 | grep -q "authenticated"; then echo "authenticated"; break; fi
  fi
done
try_cmd "netinfo" "$ADB" -s "$S" shell am start -n com.okampro.replace/.PlaybackActivity --es test_mode "netinfo" >/dev/null
sleep 15
if wait_device 120; then
  "$ADB" -s "$S" logcat -d -v time -s SdMedia:V Telemetry:V > "$OUT/lan_http_probe_log.txt" 2>&1 || true
  echo "=== NETINFO ==="
  grep 'netinfo' "$OUT/lan_http_probe_log.txt" || true
fi
echo "DONE"
