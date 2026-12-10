#!/usr/bin/env bash
# Unattended Phase-1 live test: install, inject credentials, launch direct-P2P,
# capture filtered logcat + screenshot. Secrets are read from a gitignored file
# and never printed.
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
BASE="$(cd "$SCRIPT_DIR/.." && pwd)"
CREDS="$BASE/research/analysis/.okam_test_creds.json"
APK="$BASE/android-project/app/build/outputs/apk/debug/app-debug.apk"
OUT="$BASE/research/analysis"

UID_VAL=$(python3 -c "import json;print(json.load(open('$CREDS'))['uid'])")
PWD_VAL=$(python3 -c "import json;print(json.load(open('$CREDS'))['pwd'])")

wait_online() {
  for i in $(seq 1 200); do
    s="$("$ADB" -s "$SERIAL" get-state 2>/dev/null)"
    [ "$s" = "device" ] && return 0
    sleep 0.5
  done
  return 1
}

run_retry() {
  local desc="$1"; shift
  for i in $(seq 1 20); do
    if wait_online; then
      if "$@" >/dev/null 2>&1; then echo "[ok] $desc"; return 0; fi
    fi
    sleep 1
  done
  echo "[FAIL] $desc"
  return 1
}

echo "== install =="
run_retry "install apk" "$ADB" -s "$SERIAL" install -r "$(adbpath "$APK")"

echo "== launch (direct P2P, masked uid) =="
wait_online
"$ADB" -s "$SERIAL" shell am force-stop com.okampro.replace
"$ADB" -s "$SERIAL" logcat -c
"$ADB" -s "$SERIAL" shell am start -n com.okampro.replace/.MainActivity --es uid "$UID_VAL" --es pwd "$PWD_VAL"
echo "launch intent sent"

echo "== wait 50s for P2P handshake + stream =="
sleep 50

echo "== capture logcat =="
wait_online
"$ADB" -s "$SERIAL" logcat -d -v time -s P2PClient:V JNIApi:V Eye4Api:V VideoFrameAssembler:V H264Decoder:V OKamPro:V AndroidRuntime:E > "$OUT/p2p_session_log.txt" 2>&1
echo "logcat lines: $(wc -l < "$OUT/p2p_session_log.txt")"

echo "== screenshot =="
wait_online
"$ADB" -s "$SERIAL" exec-out screencap -p > "$OUT/live_stream_test.png" 2>/dev/null
ls -la "$OUT/live_stream_test.png"

echo "DONE"
