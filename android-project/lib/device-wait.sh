#!/usr/bin/env bash
# Shared adb helpers for the on-device SD experiments.
#
# The phone's USB link to the Windows host drops every few minutes (offline or
# absent, then back). Every step of an experiment therefore has to wait for the
# device rather than assume it, or a trial records a "failure" that is only a
# missing cable. Source this after setting $ADB and $SERIAL.
#
# Usage:
#   . "$(dirname "$0")/lib/device-wait.sh"
#   okam_adb_wait 300 && okam_adb_shell logcat -c

okam_device_state() {
  "$ADB" devices 2>/dev/null | tr -d '\r' | awk -v s="$SERIAL" '$1==s{print $2}'
}

# Wait for the device to be usable, reconnecting as needed. Returns non-zero if
# it never came back inside the timeout.
okam_adb_wait() {
  local timeout_sec="${1:-300}" deadline=$(( SECONDS + ${1:-300} ))
  while (( SECONDS < deadline )); do
    case "$(okam_device_state)" in
      device) return 0 ;;
      *) "$ADB" reconnect device >/dev/null 2>&1 ;;
    esac
    sleep 2
  done
  return 1
}

# Run one adb command against the target once it is online. Retries the whole
# command once if the link dropped mid-flight.
okam_adb() {
  local attempt
  for attempt in 1 2 3; do
    okam_adb_wait 240 || return 1
    if "$ADB" -s "$SERIAL" "$@" 2>/dev/null; then return 0; fi
    sleep 3
  done
  return 1
}

okam_adb_shell() { okam_adb shell "$@"; }
