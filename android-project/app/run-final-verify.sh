#!/usr/bin/env bash
# Final productization verification: install, relaunch, auto sign-in, screenshot.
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
. "$(dirname "${BASH_SOURCE[0]}")/../lib/device.sh"
okam_resolve_serial "$ADB" || exit 1
S="$SERIAL"

APK="$PROJECT_ROOT/android-project/app/build/outputs/apk/debug/app-debug.apk"
OUT="$PROJECT_ROOT/research/analysis"

wait_device() {
  local t="${1:-1200}"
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

echo "waiting for stable device..."
if ! wait_device; then echo "FAIL: device never stable"; exit 1; fi

for (( i = 1; i <= 25; i++ )); do
  if wait_device 300; then
    rc=0
    r="$("$ADB" -s "$S" install -r "$(adbpath "$APK")" 2>&1)" || rc=$?
    if grep -q "Success" <<<"$r"; then echo "INSTALLED (attempt $i)"; break; fi
  fi
  sleep 5
done

# Relaunch through the product flow; stored credentials auto sign-in.
if wait_device 300; then "$ADB" -s "$S" shell am force-stop com.okampro.replace >/dev/null 2>&1 || true; fi
if wait_device 300; then "$ADB" -s "$S" logcat -c >/dev/null 2>&1 || true; fi
if wait_device 300; then "$ADB" -s "$S" shell am start -n com.okampro.replace/.LoginActivity >/dev/null 2>&1 || true; fi
sleep 18

# Auto sign-in lands on the device list; tap the first camera.
if wait_device 300; then "$ADB" -s "$S" shell "su -c 'input tap 540 379'" >/dev/null 2>&1 || true; fi
sleep 30

if wait_device 300; then
  "$ADB" -s "$S" shell screencap -p /sdcard/_m.png >/dev/null 2>&1 || true
  "$ADB" -s "$S" pull /sdcard/_m.png "$(adbpath "$OUT/product_main_refined_test.png")" >/dev/null 2>&1 || true
  "$ADB" -s "$S" shell rm /sdcard/_m.png >/dev/null 2>&1 || true
  echo "=== app log ==="
  "$ADB" -s "$S" logcat -d -v time -s OKamPro:I DeviceList:I AuthRepository:I | tail -n 18 || true
fi
echo "DONE"
