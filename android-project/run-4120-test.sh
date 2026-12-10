#!/usr/bin/env bash
# cmd=4120 SD playback-mode investigation, resilient to USB drops.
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
CLIP="20260829155319_100.mp4"
SIZE=4143442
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
  local timeout_sec="${1:-600}"
  local deadline=$(( SECONDS + timeout_sec ))
  while (( SECONDS < deadline )); do
    if "$ADB" devices 2>/dev/null | grep -qE "${S}[[:space:]]+device"; then
      return 0
    fi
    "$ADB" reconnect offline >/dev/null 2>&1 || true
    sleep 3
  done
  return 1
}

retry() {
  local desc="$1"; shift
  local tries=8
  if [ "${1:-}" = "-t" ]; then tries="$2"; shift 2; fi
  local i r rc
  for (( i = 1; i <= tries; i++ )); do
    if wait_device; then
      rc=0
      r="$("$@" 2>&1)" || rc=$?
      if [ "$rc" -eq 0 ] || ! grep -qE 'device (offline|not found)' <<<"$r"; then
        echo "[ok] $desc"
        if [ -n "$r" ]; then printf '%s\n' "$r"; fi
        return 0
      fi
    fi
    echo "[retry $i] $desc"
    sleep 4
  done
  echo "[FAIL] $desc"
  return 0
}

echo "== install =="
retry "install" "$ADB" -s "$S" install -r "$(adbpath "$APK")" >/dev/null

echo "== session =="
retry "force-stop" "$ADB" -s "$S" shell am force-stop com.okampro.replace >/dev/null
retry "logcat clear" "$ADB" -s "$S" logcat -c >/dev/null
retry "launch main" "$ADB" -s "$S" shell am start -n com.okampro.replace/.MainActivity --es uid "$CRED_UID" --es pwd "$CRED_PWD" >/dev/null

flowing="False"
i=0
for (( i = 0; i < 30; i++ )); do
  sleep 3
  if wait_device 30; then
    if "$ADB" -s "$S" logcat -d -s OKamPro:I 2>&1 | grep -q "VIDEO FLOWING"; then flowing="True"; break; fi
  fi
done
echo "video flowing = $flowing"
if [ "$flowing" != "True" ]; then echo "ABORT: no live stream"; exit 1; fi

echo "== cmd=4120 investigation =="
retry "launch investigation" "$ADB" -s "$S" shell am start -n com.okampro.replace/.PlaybackActivity \
    --es test_mode "4120_switch" --es file "$CLIP" --el size "$SIZE" >/dev/null

i=0
for (( i = 0; i < 60; i++ )); do
  sleep 6
  if wait_device 30; then
    log="$("$ADB" -s "$S" logcat -d -s Playback:I 2>&1 || true)"
    if grep -q "download finished" <<<"$log"; then echo "COMPLETE after $((i*6))s"; break; fi
  fi
done

echo "== capture =="
if wait_device 120; then
  "$ADB" -s "$S" logcat -d -v time -s P2PClient:V SdMedia:V Playback:V VideoFrameAssembler:V Mp4Muxer:V SdDownload:V > "$OUT/mode_4120_playback_log.txt" 2>&1 || true
  echo "log lines: $(grep -cE '.' "$OUT/mode_4120_playback_log.txt" 2>/dev/null || true)"
  remote="/sdcard/Android/data/com.okampro.replace/files/Movies/OKAM_${CLIP%.mp4}.mp4"
  "$ADB" -s "$S" pull "$remote" "$(adbpath "$OUT/mode_4120_download_test.mp4")" >/dev/null 2>&1 || true
  if [ -e "$OUT/mode_4120_download_test.mp4" ]; then
    len="$(stat -c %s "$OUT/mode_4120_download_test.mp4")"
    pct="$(awk -v l="$len" -v s="$SIZE" 'BEGIN { if (s > 0) printf "%.1f", 100.0*l/s; else printf "0" }')"
    echo "PULLED $len bytes of $SIZE ($pct%)"
  fi
fi
echo "DONE"
