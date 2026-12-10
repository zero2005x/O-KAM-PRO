#!/usr/bin/env bash
# Retry-until-online verification of the launched app: process alive, crash log, screenshot.
set -u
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

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUTDIR="$(cd "$SCRIPT_DIR/.." && pwd)/research/analysis"

PID=""
CRASH=""
SHOT=0

for i in $(seq 1 240); do
  state="$("$ADB" -s "$SERIAL" get-state 2>/dev/null)"
  if [ "$state" != "device" ]; then sleep 0.5; continue; fi

  # ensure app is launched (idempotent)
  "$ADB" -s "$SERIAL" shell am start -n com.okampro.replace/.MainActivity >/dev/null 2>&1

  if [ -z "$PID" ]; then
    PID="$("$ADB" -s "$SERIAL" shell pidof com.okampro.replace 2>/dev/null | tr -d '\r')"
    if [ -n "$PID" ]; then echo "[$i] PROCESS ALIVE pid=$PID"; fi
  fi

  if [ -z "$CRASH" ]; then
    CRASH="$("$ADB" -s "$SERIAL" logcat -d 2>/dev/null | grep -E "FATAL EXCEPTION|AndroidRuntime.*com.okampro.replace|UnsatisfiedLinkError" | head -20)"
    if [ -n "$CRASH" ]; then echo "[$i] CRASH DETECTED"; echo "$CRASH"; fi
  fi

  if [ "$SHOT" -eq 0 ]; then
    if "$ADB" -s "$SERIAL" exec-out screencap -p > "$OUTDIR/live_stream_test.png" 2>/dev/null; then
      if [ -s "$OUTDIR/live_stream_test.png" ]; then SHOT=1; echo "[$i] screenshot saved"; fi
    fi
  fi

  if [ -n "$PID" ] && [ "$SHOT" -eq 1 ]; then
    echo "VERIFY DONE pid=$PID shot=$SHOT"
    exit 0
  fi
  sleep 0.5
done
echo "RESULT PID=${PID:-} SHOT=$SHOT"
[ -n "$PID" ]
