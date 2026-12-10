#!/usr/bin/env bash
# Verify the SD replay fix on the phone.
#
# Measured before the fix, through the app's own replay path (2026-09-19):
#   * 5 of 5 replays on a reused P2P session returned zero bytes on channel 4;
#   * the session's first replay returned 411,710 bytes and a decoded frame.
# The camera serves one replay per P2P session (docs/P2P_SD_PLAYBACK.md 4.2),
# and the app kept one session for its whole lifetime.
#
# This seeds one session, then replays clip after clip on it. Before the fix
# every round after the first was empty; the fix must reopen the session for
# each replay, so every round must get media.
#
# Usage: SERIAL=<serial> ./verify-sd-replay-fix.sh [rounds]
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$HERE/.." && pwd)"
ADB="${ADB:-/mnt/c/Users/<WIN_USER>/AppData/Local/Android/Sdk/platform-tools/adb.exe}"
SERIAL="${SERIAL:-}"
ROUNDS="${1:-3}"
PKG=com.okampro.replace
# Three short event clips from the same day, so a round cannot succeed by
# replaying the previous round's file.
CLIPS=(20260919072244_010.mp4 20260919083356_010.mp4 20260919130159_010.mp4)

[ -n "$SERIAL" ] || { echo "set SERIAL=<device>" >&2; exit 2; }
. "$HERE/lib/device-wait.sh"

PY=python3
[ -x "$PROJECT_ROOT/.venv-frida/bin/python" ] && PY="$PROJECT_ROOT/.venv-frida/bin/python"
CREDS="$PROJECT_ROOT/research/analysis/.okam_test_creds.json"
CAM_UID="$("$PY" -c 'import json,sys;print(json.load(open(sys.argv[1]))["uid"])' "$CREDS")"
CAM_PWD="$("$PY" -c 'import json,sys;print(json.load(open(sys.argv[1]))["pwd"])' "$CREDS")"

out="$HERE/sd_replay_fix_verification.log"
echo "round,clip,channel4_bytes,frames_rendered,first_frame_s,session_reopened" | tee "$out"

echo "== waiting for the phone =="
okam_adb_wait 1800 || { echo "FAIL: device never came back"; exit 1; }

echo "== install the fixed build =="
okam_adb push "$PROJECT_ROOT/research/private/okam-debug-okamkey.apk" /data/local/tmp/okam-debug.apk | tail -1
okam_adb shell pm install -r -d /data/local/tmp/okam-debug.apk | tail -1

echo "== seed one P2P session =="
okam_adb shell am force-stop "$PKG" >/dev/null
sleep 3
okam_adb shell logcat -c >/dev/null
okam_adb shell am start -a com.okampro.replace.PROBE -n "$PKG/.TestHarnessActivity" --es uid "$CAM_UID" --es pwd "$CAM_PWD" >/dev/null
authed=no
for _ in $(seq 1 25); do
  sleep 3
  if okam_adb shell logcat -d -s SessionConnector:I OKamPro:I | grep -q "authenticated"; then authed=yes; break; fi
done
echo "session established = $authed"
[ "$authed" = yes ] || { echo "FAIL: no session"; exit 1; }

for round in $(seq 1 "$ROUNDS"); do
  clip="${CLIPS[$(( (round - 1) % ${#CLIPS[@]} ))]}"
  okam_adb shell logcat -c >/dev/null
  okam_adb shell am start -a com.okampro.replace.PROBE -n "$PKG/.TestHarnessActivity" --es play "$clip" >/dev/null
  started=$(date +%s)
  first_frame=""
  for _ in $(seq 1 30); do
    sleep 2
    log="$(okam_adb shell logcat -d -s P2PClient:I H264Decoder:I Playback:I SessionConnector:I)"
    if [ -z "$first_frame" ] && grep -q "rendered frame #" <<<"$log"; then first_frame=$(( $(date +%s) - started )); fi
    if [ -n "$first_frame" ] && [ $(( $(date +%s) - started )) -gt $(( first_frame + 8 )) ]; then break; fi
    grep -q "playback ended" <<<"$log" && break
  done
  log="$(okam_adb shell logcat -d -s P2PClient:I H264Decoder:I Playback:I SessionConnector:I)"
  bytes=$(grep -o "channel=4 len=[0-9]*" <<<"$log" | sed 's/.*len=//' | paste -sd+ | bc 2>/dev/null); bytes=${bytes:-0}
  frames=$(grep -c "rendered frame #" <<<"$log")
  reopened=$(grep -c "reopening the P2P session" <<<"$log")
  echo "$round,$clip,$bytes,$frames,${first_frame:-none},$reopened" | tee -a "$out"

  # Finish this screen before the next round: its monitor job lives in the
  # activity's scope, so a left-over instance would keep polling alongside the
  # next one.
  okam_adb shell input keyevent 4 >/dev/null
  sleep 6
done

echo "log written to $out"
