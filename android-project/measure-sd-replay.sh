#!/usr/bin/env bash
# Measure how often an SD replay comes back empty on the real camera.
#
# docs/P2P_SD_PLAYBACK.md 6.2 says roughly one attempt in three returns
# `result= 0;` and then zero packets, that the same file succeeds and fails on
# different attempts, and that an empty replay is retryable rather than
# evidence of an unplayable file. This drives the app's own replay path
# (TestHarnessActivity -> PlaybackActivity --es play, debug build only) once
# per round and records, from logcat, whether any channel-4 bytes arrived and
# whether a frame was rendered.
#
# Usage: SERIAL=<serial> ./measure-sd-replay.sh [rounds] [file]
set -u

ADB="${ADB:-/mnt/c/Users/<WIN_USER>/AppData/Local/Android/Sdk/platform-tools/adb.exe}"
SERIAL="${SERIAL:-}"
ROUNDS="${1:-5}"
FILE="${2:-20260919072244_010.mp4}"
PKG=com.okampro.replace
RECOVERY_SEC=55

[ -n "$SERIAL" ] || { echo "set SERIAL=<device>" >&2; exit 2; }

out="$(dirname "$0")/sd_replay_attempts.log"
: > "$out"

echo "round,empty,channel4_bytes,frames_rendered,first_frame_s,outcome" | tee -a "$out"

for round in $(seq 1 "$ROUNDS"); do
  "$ADB" -s "$SERIAL" shell logcat -c
  "$ADB" -s "$SERIAL" shell am start -a com.okampro.replace.PROBE -n "$PKG/.TestHarnessActivity" --es play "$FILE" >/dev/null 2>&1

  started=$(date +%s)
  first_frame=""
  outcome="timeout"
  for _ in $(seq 1 30); do
    sleep 2
    log="$("$ADB" -s "$SERIAL" shell logcat -d -s P2PClient:I Playback:I H264Decoder:I 2>/dev/null | tr -d '\r')"
    if [ -z "$first_frame" ] && grep -q "rendered frame #" <<<"$log"; then
      first_frame=$(( $(date +%s) - started ))
    fi
    if grep -q "playback ended" <<<"$log"; then outcome="ended"; break; fi
    if [ -n "$first_frame" ] && [ $(( $(date +%s) - started )) -gt $(( first_frame + 12 )) ]; then
      outcome="playing"; break
    fi
  done

  log="$("$ADB" -s "$SERIAL" shell logcat -d -s P2PClient:I Playback:I H264Decoder:I 2>/dev/null | tr -d '\r')"
  bytes=$(grep -o "channel=4 len=[0-9]*" <<<"$log" | sed 's/.*len=//' | paste -sd+ | bc 2>/dev/null)
  bytes=${bytes:-0}
  frames=$(grep -c "rendered frame #" <<<"$log")
  if [ "$bytes" -eq 0 ]; then empty="YES"; else empty="no"; fi

  echo "$round,$empty,$bytes,$frames,${first_frame:-none},$outcome" | tee -a "$out"

  "$ADB" -s "$SERIAL" shell input keyevent 4 >/dev/null 2>&1
  [ "$round" -lt "$ROUNDS" ] && sleep "$RECOVERY_SEC"
done

echo "log written to $out"
