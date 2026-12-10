#!/usr/bin/env bash
# Headless SD-clip offset-stepped download test.
# Waits for the device, installs, opens a P2P session, runs the stepped
# download, then captures the log, the pulled MP4 and a screenshot.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

CLIP="20260829155319_100.mp4"
SIZE=4143442
STEP_SEC=1
BUDGET_SEC=300

usage() {
  echo "usage: $(basename "$0") [-Clip <file.mp4>] [-Size <bytes>] [-StepSec <n>] [-BudgetSec <n>]"
}

while [ $# -gt 0 ]; do
  case "$1" in
    -Clip|--Clip|--clip)     CLIP="${2:?missing value for $1}"; shift 2 ;;
    -Clip=*|--clip=*)        CLIP="${1#*=}"; shift ;;
    -Size|--Size|--size)     SIZE="${2:?missing value for $1}"; shift 2 ;;
    -Size=*|--size=*)        SIZE="${1#*=}"; shift ;;
    -StepSec|--StepSec|--step) STEP_SEC="${2:?missing value for $1}"; shift 2 ;;
    -StepSec=*|--StepSec=*|--step=*) STEP_SEC="${1#*=}"; shift ;;
    -BudgetSec|--BudgetSec|--budget) BUDGET_SEC="${2:?missing value for $1}"; shift 2 ;;
    -BudgetSec=*|--BudgetSec=*|--budget=*) BUDGET_SEC="${1#*=}"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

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
  local timeout_sec="$1"
  local deadline=$(( SECONDS + timeout_sec ))
  while (( SECONDS < deadline )); do
    if "$ADB" devices 2>/dev/null | grep -qE "${SERIAL}[[:space:]]+device"; then
      return 0
    fi
    sleep 2
  done
  return 1
}

echo "== waiting for device =="
if ! wait_device 1800; then echo "FAIL: device never came online"; exit 1; fi
echo "device online"

echo "== install =="
"$ADB" -s "$SERIAL" install -r "$(adbpath "$APK")" || true

echo "== open P2P session =="
"$ADB" -s "$SERIAL" shell am force-stop com.okampro.replace || true
"$ADB" -s "$SERIAL" logcat -c || true
"$ADB" -s "$SERIAL" shell am start -n com.okampro.replace/.MainActivity --es uid "$CRED_UID" --es pwd "$CRED_PWD" >/dev/null 2>&1 || true

authed="False"
i=0
for (( i = 0; i < 40; i++ )); do
  sleep 3
  if "$ADB" -s "$SERIAL" logcat -d -s OKamPro:I MainActivity:I 2>/dev/null | grep -q "authenticated"; then authed="True"; break; fi
done
echo "P2P authenticated = $authed (after $((i*3))s)"
if [ "$authed" != "True" ]; then
  "$ADB" -s "$SERIAL" logcat -d -v time -s OKamPro:V P2PClient:V JNIApi:V > "$OUT/sd_offset_download_log.txt" 2>&1 || true
  echo "FAIL: no P2P session; log at $OUT/sd_offset_download_log.txt"
  exit 1
fi

echo "== stepped download: $CLIP (size=$SIZE step=${STEP_SEC}s budget=${BUDGET_SEC}s) =="
"$ADB" -s "$SERIAL" shell am start -n com.okampro.replace/.PlaybackActivity \
    --es download "$CLIP" --el "$SIZE" --ei step "$STEP_SEC" --ei budget "$BUDGET_SEC" >/dev/null 2>&1 || true

finished="False"
limit=$(( (BUDGET_SEC + 90) / 5 ))
i=0
for (( i = 0; i < limit; i++ )); do
  sleep 5
  log="$("$ADB" -s "$SERIAL" logcat -d -s Playback:I SdDownload:I 2>/dev/null || true)"
  if grep -q "download finished" <<<"$log"; then finished="True"; break; fi
  last="$(grep "step #" <<<"$log" | tail -n 1 || true)"
  if [ -n "$last" ]; then echo "  $last"; fi
done
echo "download finished = $finished (after $((i*5))s)"

echo "== capture =="
"$ADB" -s "$SERIAL" logcat -d -v time -s Playback:V SdDownload:V SdMedia:V Mp4Muxer:V VideoFrameAssembler:V P2PClient:V AndroidRuntime:E > "$OUT/sd_offset_download_log.txt" 2>&1 || true
echo "log lines: $(grep -cE '.' "$OUT/sd_offset_download_log.txt" || true)"

remote="/sdcard/Android/data/com.okampro.replace/files/Movies/OKAM_${CLIP%.mp4}.mp4"
"$ADB" -s "$SERIAL" pull "$remote" "$(adbpath "$OUT/sd_offset_download.mp4")" || true
if [ -e "$OUT/sd_offset_download.mp4" ]; then
  len="$(stat -c %s "$OUT/sd_offset_download.mp4")"
  pct="$(awk -v l="$len" -v s="$SIZE" 'BEGIN { if (s > 0) printf "%.1f", 100.0*l/s; else printf "0" }')"
  echo "PULLED: $len bytes of $SIZE ($pct%)"
fi
"$ADB" -s "$SERIAL" exec-out screencap -p > "$OUT/sd_offset_download.png" || true
echo "DONE"
