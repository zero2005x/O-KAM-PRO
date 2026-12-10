#!/usr/bin/env bash
# Productization verification: login error path + screenshots, resilient to USB drops.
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
  local n=12
  if [ "${1:-}" = "-n" ]; then n="$2"; shift 2; fi
  local i r rc
  for (( i = 1; i <= n; i++ )); do
    if wait_device; then
      rc=0
      r="$("$@" 2>&1)" || rc=$?
      if ! grep -qE 'device (offline|not found)' <<<"$r"; then
        if [ -n "$r" ]; then printf '%s\n' "$r"; fi
        return 0
      fi
    fi
    sleep 4
  done
  echo "[FAIL] $desc"
  return 0
}

shot() {
  local name="$1"
  try_cmd "shot $name" "$ADB" -s "$S" shell screencap -p /sdcard/_v.png >/dev/null
  try_cmd "pull $name" "$ADB" -s "$S" pull /sdcard/_v.png "$(adbpath "$OUT/$name")" >/dev/null
  try_cmd "rm" "$ADB" -s "$S" shell rm /sdcard/_v.png >/dev/null
}

try_cmd "install" "$ADB" -s "$S" install -r "$(adbpath "$APK")" >/dev/null
try_cmd "stop" "$ADB" -s "$S" shell am force-stop com.okampro.replace >/dev/null
try_cmd "wipe prefs" "$ADB" -s "$S" shell "su -c 'rm -rf /data/data/com.okampro.replace/shared_prefs'" >/dev/null
try_cmd "clear log" "$ADB" -s "$S" logcat -c >/dev/null
try_cmd "launch login" "$ADB" -s "$S" shell am start -n com.okampro.replace/.LoginActivity >/dev/null
sleep 6
shot "product_login_test.png"

echo "== entering deliberately invalid credentials =="
try_cmd "tap user" "$ADB" -s "$S" shell "su -c 'input tap 540 1084'" >/dev/null
try_cmd "type user" "$ADB" -s "$S" shell "su -c 'input text junkuser@example.invalid'" >/dev/null
sleep 1
try_cmd "tap pass" "$ADB" -s "$S" shell "su -c 'input tap 540 1291'" >/dev/null
try_cmd "type pass" "$ADB" -s "$S" shell "su -c 'input text badpassword'" >/dev/null
sleep 1
try_cmd "close kbd" "$ADB" -s "$S" shell "su -c 'input keyevent 111'" >/dev/null
sleep 1
try_cmd "tap signin" "$ADB" -s "$S" shell "su -c 'input tap 540 1650'" >/dev/null
sleep 12

echo "== resulting activity =="
try_cmd "activity" "$ADB" -s "$S" shell "dumpsys activity activities | grep mResumedActivity"
shot "product_login_error.png"

echo "== app log =="
try_cmd "log" "$ADB" -s "$S" logcat -d -v time -s Login:V AuthRepository:V Eye4Api:V CredentialStore:V DeviceList:V
echo "DONE"
