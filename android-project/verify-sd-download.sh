#!/usr/bin/env bash
# Download one SD recording through the app's own screen and report what landed.
#
# The phone's USB link drops every few minutes, so every step waits for the
# device instead of assuming it. Usage: SERIAL=<serial> ./verify-sd-download.sh [clipIndex]
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$HERE/.." && pwd)"
ADB="${ADB:-/mnt/c/Users/<WIN_USER>/AppData/Local/Android/Sdk/platform-tools/adb.exe}"
SERIAL="${SERIAL:-}"
INDEX="${1:-1}"
PKG=com.okampro.replace
[ -n "$SERIAL" ] || { echo "set SERIAL=<device>" >&2; exit 2; }
. "$HERE/lib/device-wait.sh"

dump_ui() {  # $1 = remote file, $2 = local copy
  okam_adb shell uiautomator dump "/sdcard/$1" >/dev/null
  sleep 1
  okam_adb shell uiautomator dump "/sdcard/$1" >/dev/null
  okam_adb shell cat "/sdcard/$1" > "$2" 2>/dev/null || true
}

bounds_of() {  # $1 = local xml, $2 = grep pattern, $3 = index
  tr '>' '\n' < "$1" | grep -E "$2" | grep -oE 'bounds="\[[0-9]+,[0-9]+\]\[[0-9]+,[0-9]+\]"' \
    | sed -n "$3p" | grep -oE '[0-9]+' | paste -sd' '
}

tap_bounds() {  # $1 = "x1 y1 x2 y2"
  local x y
  x=$(echo "$1" | awk '{print int(($1+$3)/2)}')
  y=$(echo "$1" | awk '{print int(($2+$4)/2)}')
  [ -n "$x" ] && [ -n "$y" ] && okam_adb shell input tap "$x" "$y" >/dev/null
  echo "$x,$y"
}

okam_adb_wait 1800 || { echo "FAIL: no device"; exit 1; }
okam_adb shell am force-stop "$PKG" >/dev/null
sleep 2
okam_adb shell logcat -c >/dev/null
okam_adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1
sleep 6
# The app may land on the device list rather than the live screen; tap the
# camera's "開啟即時監看" when it does, or every later coordinate is wrong.
TMP=$(mktemp -d)
if okam_adb shell uiautomator dump /sdcard/dd.xml >/dev/null 2>&1; then
  okam_adb shell cat /sdcard/dd.xml > "$TMP/dd.xml" 2>/dev/null || true
  if grep -q "開啟即時監看" "$TMP/dd.xml" 2>/dev/null; then
    echo "on the device list; opening the camera"
    tap_bounds "$(bounds_of "$TMP/dd.xml" '開啟即時監看' 1)" >/dev/null
  fi
fi
rm -rf "$TMP"
for _ in $(seq 1 30); do
  sleep 3
  okam_adb shell logcat -d -s OKamPro:I | grep -q "VIDEO FLOWING" && break
done
echo "live view up"
sleep 8
okam_adb shell input tap 539 1830 >/dev/null      # SD 卡 button on the live screen
for _ in $(seq 1 60); do
  sleep 4
  okam_adb shell logcat -d -s Playback:I | grep -q "sd screen:" && break
done
echo "listing: $(okam_adb shell logcat -d -s SdMedia:I | grep -o 'queryCard.*' | tail -1)"

TMP=$(mktemp -d)
dump_ui ui_list.xml "$TMP/list.xml"
echo "tap clip #$INDEX at $(tap_bounds "$(bounds_of "$TMP/list.xml" 'text1' "$INDEX")")"
sleep 12
dump_ui ui_player.xml "$TMP/player.xml"
grep -oE 'text="已選取[^"]*"' "$TMP/player.xml" | head -1
DL=$(bounds_of "$TMP/player.xml" 'btnDownload' 1)
echo "tap 下載 at $(tap_bounds "$DL")"

for i in $(seq 1 40); do
  sleep 5
  okam_adb shell logcat -d -s Playback:I | grep -qE "download finished|已儲存|只收到|相機沒有回傳" && break
done
echo "--- downloader ---"
okam_adb shell logcat -d -s Mp4Muxer:I SdDownload:I Playback:I \
  | grep -E "audio header|muxer started|muxer closed|recipe '|done:|download finished|已儲存|只收到|相機沒有" | tail -8
echo "--- gallery ---"
okam_adb shell ls -la /sdcard/DCIM/O-KAM/ | tail -3
rm -rf "$TMP"
