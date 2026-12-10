#!/usr/bin/env bash
# One replay per step, with a settle pause and a full log per step.
#
# The point is to separate "the camera served nothing" from "the app never
# asked": each step's trace keeps the TX of the replay CGI, the command
# acknowledgements and the channel-4 reads together.
#
# Usage: SERIAL=<serial> ./trace-sd-replay.sh [steps]
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$HERE/.." && pwd)"
ADB="${ADB:-/mnt/c/Users/<WIN_USER>/AppData/Local/Android/Sdk/platform-tools/adb.exe}"
SERIAL="${SERIAL:-}"
STEPS="${1:-3}"
PKG=com.okampro.replace
SETTLE="${SETTLE:-45}"
CLIPS=(20260919072244_010.mp4 20260919083356_010.mp4 20260919130159_010.mp4 20260919130203_010.mp4)

[ -n "$SERIAL" ] || { echo "set SERIAL=<device>" >&2; exit 2; }
. "$HERE/lib/device-wait.sh"
PY=python3
[ -x "$PROJECT_ROOT/.venv-frida/bin/python" ] && PY="$PROJECT_ROOT/.venv-frida/bin/python"
CREDS="$PROJECT_ROOT/research/analysis/.okam_test_creds.json"
CAM_UID="$("$PY" -c 'import json,sys;print(json.load(open(sys.argv[1]))["uid"])' "$CREDS")"
CAM_PWD="$("$PY" -c 'import json,sys;print(json.load(open(sys.argv[1]))["pwd"])' "$CREDS")"
OUT="$PROJECT_ROOT/research/private"
mkdir -p "$OUT"

okam_adb_wait 1800 || { echo "FAIL: no device"; exit 1; }
okam_adb push "$PROJECT_ROOT/research/private/okam-debug-okamkey.apk" /data/local/tmp/okam-debug.apk >/dev/null
okam_adb shell pm install -r -d /data/local/tmp/okam-debug.apk >/dev/null
okam_adb shell am force-stop "$PKG" >/dev/null
sleep 3
okam_adb shell logcat -c >/dev/null
okam_adb shell am start -a com.okampro.replace.PROBE -n "$PKG/.TestHarnessActivity" --es uid "$CAM_UID" --es pwd "$CAM_PWD" >/dev/null
for _ in $(seq 1 25); do
  sleep 3
  okam_adb shell logcat -d -s SessionConnector:I | grep -q authenticated && break
done
echo "session up; letting the camera settle for ${SETTLE}s"
sleep "$SETTLE"

for step in $(seq 1 "$STEPS"); do
  clip="${CLIPS[$(( (step - 1) % ${#CLIPS[@]} ))]}"
  okam_adb shell logcat -c >/dev/null
  okam_adb shell am start -a com.okampro.replace.PROBE -n "$PKG/.TestHarnessActivity" --es play "$clip" >/dev/null
  sleep 45
  okam_adb shell logcat -d -v time -s Playback:V P2PClient:V SessionConnector:V H264Decoder:V TestHarness:V \
    > "$OUT/sd_replay_trace_$step.log" 2>&1
  bytes=$(grep -o "channel=4 len=[0-9]*" "$OUT/sd_replay_trace_$step.log" | awk -F= '{s+=$3} END {print s+0}')
  reopened=$(grep -c "reopening the P2P session" "$OUT/sd_replay_trace_$step.log")
  asked=$(grep -c "streamid=4&filename" "$OUT/sd_replay_trace_$step.log")
  frames=$(grep -c "rendered frame #" "$OUT/sd_replay_trace_$step.log")
  echo "step $step clip=$clip replay_requests=$asked channel4_bytes=$bytes frames=$frames reopens=$reopened"
  okam_adb shell input keyevent 4 >/dev/null
  sleep 5
done
echo "traces in $OUT/sd_replay_trace_*.log"
