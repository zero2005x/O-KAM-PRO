#!/usr/bin/env bash
# Bash port of auto-deploy.bat: wait for the phone, install the APK, launch it.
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

APK="$PROJECT_ROOT/android-project/app/build/outputs/apk/debug/app-debug.apk"
. "$SCRIPT_DIR/lib/device.sh"
okam_resolve_serial "$ADB" || exit 1


echo "==== auto-deploy loop (waits for device online) ===="
online=0
for (( i = 1; i <= 90; i++ )); do
  # The .bat used a findstr regex anchored on the serial followed by
  # "[ ]*device", which cannot match the TAB adb actually prints between serial
  # and state; use \s+ instead.
  if "$ADB" devices 2>/dev/null | grep -qE "${SERIAL}[[:space:]]+device"; then
    online=1
    echo "DEVICE ONLINE, installing APK..."
    rc=0
    "$ADB" install -r "$(adbpath "$APK")" || rc=$?
    echo "install exit: $rc"
    "$ADB" shell am start -n com.okampro.replace/.MainActivity || true
    break
  fi
  sleep 2
done

if [ "$online" -ne 1 ]; then
  echo "==== device did not come online within the window ===="
fi
