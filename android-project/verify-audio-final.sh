#!/usr/bin/env bash
# Try the harness download until the camera serves one, then report the mp4.
#
# The camera refuses this client intermittently (measured refusal windows of
# minutes, after a replay), so a single attempt proves nothing. Each attempt is
# a headless download with no preview replay in front of it, which is the case
# that worked on 2026-09-20 12:22.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$HERE/.." && pwd)"
ADB="${ADB:-/mnt/c/Users/<WIN_USER>/AppData/Local/Android/Sdk/platform-tools/adb.exe}"
SERIAL="${SERIAL:-}"
PKG=com.okampro.replace
CLIP="${1:-20260920093831_010.mp4}"
SIZE="${2:-468109}"
[ -n "$SERIAL" ] || { echo "set SERIAL=<device>" >&2; exit 2; }
. "$HERE/lib/device-wait.sh"

for attempt in $(seq 1 6); do
  echo "=== attempt $attempt ==="
  okam_adb shell am force-stop "$PKG" >/dev/null 2>&1
  sleep 3
  okam_adb shell logcat -c >/dev/null 2>&1
  okam_adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1
  sleep 8
  TMP=$(mktemp -d)
  okam_adb shell uiautomator dump /sdcard/va.xml >/dev/null 2>&1
  okam_adb shell cat /sdcard/va.xml > "$TMP/ui.xml" 2>/dev/null || true
  if grep -q "開啟即時監看" "$TMP/ui.xml" 2>/dev/null; then
    CO=$(tr '>' '\n' < "$TMP/ui.xml" | grep '開啟即時監看' | grep -oE 'bounds="\[[0-9]+,[0-9]+\]\[[0-9]+,[0-9]+\]"' | head -1 | grep -oE '[0-9]+' | paste -sd' ')
    X=$(echo "$CO" | awk '{print int(($1+$3)/2)}'); Y=$(echo "$CO" | awk '{print int(($2+$4)/2)}')
    [ -n "$X" ] && okam_adb shell input tap "$X" "$Y" >/dev/null
  fi
  rm -rf "$TMP"
  for _ in $(seq 1 25); do sleep 3; okam_adb shell logcat -d -s OKamPro:I | grep -q "VIDEO FLOWING" && break; done
  sleep 5
  okam_adb shell logcat -c >/dev/null 2>&1
  okam_adb shell am start -a com.okampro.replace.PROBE -n "$PKG/.TestHarnessActivity" \
      --es download "$CLIP" --el size "$SIZE" >/dev/null 2>&1
  for _ in $(seq 1 40); do
    sleep 10
    okam_adb shell logcat -d -s Playback:I | grep -qE "download finished" && break
  done
  line=$(okam_adb shell logcat -d -s Playback:I | grep -o "download finished.*" | tail -1)
  echo "  $line"
  case "$line" in
    *"bytes=0/"*) echo "  camera served nothing; waiting 90s"; sleep 90; continue;;
    *download*) break;;
  esac
done

echo "--- pulling the result ---"
remote=$(okam_adb shell ls /sdcard/DCIM/O-KAM/ | tr -d '\r' | grep -i "OKAM_${CLIP%.mp4}" | tail -1)
echo "file: $remote"
if [ -n "$remote" ]; then
  "$ADB" -s "$SERIAL" pull "/sdcard/DCIM/O-KAM/$remote" "$PROJECT_ROOT/research/private/final_audio_check.mp4" >/dev/null 2>&1
  ffprobe -v error -show_entries stream=codec_name,codec_type,sample_rate,channels,width,height,nb_frames,duration \
    -of default=noprint_wrappers=1 "$PROJECT_ROOT/research/private/final_audio_check.mp4" 2>&1 | head -20
fi
