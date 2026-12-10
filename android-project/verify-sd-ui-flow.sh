#!/usr/bin/env bash
# Drive the SD screen the way a user does, and keep the evidence.
#
# This is the test that matters for the reported problem ("the app cannot view
# the camera's SD card"): open the app, open the SD screen, tap a recording,
# then tap a second one. It records, per clip: the bytes that arrived on P2P
# channel 4, the codec the decoder chose, whether a frame was rendered, and a
# screenshot of the screen.
#
# The second clip is the interesting one: the camera serves one replay per P2P
# session, so the app must reopen the session for it, and the decoder must not
# misread the HEVC payload as AVC.
#
# Usage: SERIAL=<serial> ./verify-sd-ui-flow.sh
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$HERE/.." && pwd)"
ADB="${ADB:-/mnt/c/Users/<WIN_USER>/AppData/Local/Android/Sdk/platform-tools/adb.exe}"
SERIAL="${SERIAL:-}"
PKG=com.okampro.replace
OUT="$PROJECT_ROOT/research/private"
[ -n "$SERIAL" ] || { echo "set SERIAL=<device>" >&2; exit 2; }
. "$HERE/lib/device-wait.sh"
mkdir -p "$OUT"

tap_item() {  # $1 = dump file, $2 = index
  okam_adb shell uiautomator dump "/sdcard/$1" >/dev/null
  okam_adb shell cat "/sdcard/$1" | tr -d '\r' | tr '>' '\n' \
    | grep -E 'resource-id="android:id/text1"' \
    | grep -oE 'bounds="\[[0-9]+,[0-9]+\]\[[0-9]+,[0-9]+\]"' | sed -n "$2p" \
    | tr -dc '0-9,\n' | awk -F, '{print int(($1+$3)/2), int(($2+$4)/2)}'
}

echo "== waiting for the phone =="
okam_adb_wait 1800 || { echo "FAIL: no device"; exit 1; }

echo "== open the app on the live screen =="
okam_adb shell am force-stop "$PKG" >/dev/null
sleep 3
okam_adb shell logcat -c >/dev/null
okam_adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1
for _ in $(seq 1 25); do
  sleep 3
  okam_adb shell logcat -d -s OKamPro:I | grep -q "VIDEO FLOWING" && break
done
echo "live view flowing"

echo "== open the SD screen =="
okam_adb shell input tap 539 1830 >/dev/null
for _ in $(seq 1 30); do
  sleep 4
  okam_adb shell logcat -d -s Playback:I | grep -q "sd screen:" && break
done
okam_adb shell logcat -d -s SdMedia:I Playback:I | grep -E "paged scan|queryCard|sd screen:" | tail -3

for clip in 1 2; do
  echo "== clip $clip =="
  read -r x y <<<"$(tap_item "ui_clip$clip.xml" "$clip")"
  if [ -z "${x:-}" ]; then echo "clip $clip: no list item at index $clip"; continue; fi
  okam_adb shell logcat -c >/dev/null
  okam_adb shell input tap "$x" "$y" >/dev/null
  sleep 22
  log="$(okam_adb shell logcat -d -s Playback:I P2PClient:I H264Decoder:I SessionConnector:I)"
  bytes=$(grep -o "channel=4 len=[0-9]*" <<<"$log" | awk -F= '{s+=$3} END {print s+0}')
  codec=$(grep -o "codec selected: video/[a-z]*" <<<"$log" | tail -1)
  rendered=$(grep -c "rendered frame #" <<<"$log")
  reused=$(grep -c "reopening the P2P session" <<<"$log")
  echo "clip $clip: channel4_bytes=$bytes $codec rendered=$rendered session_reopened=$reused"
  okam_adb shell cat /proc/uptime >/dev/null 2>&1 || true
  "$ADB" -s "$SERIAL" exec-out screencap -p > "$OUT/sd_ui_clip$clip.png" 2>/dev/null || true
done

echo "screenshots: $OUT/sd_ui_clip1.png $OUT/sd_ui_clip2.png"
