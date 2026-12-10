#!/usr/bin/env bash
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Catch the flaky USB "online" window, capture the phone's Wi-Fi IP, and
# switch adbd to TCP listening (port 5555) so the rest of the flow can run
# over a stable wireless link.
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


IP=""
TCPIP_DONE=0

for i in $(seq 1 240); do
  state="$("$ADB" -s "$SERIAL" get-state 2>/dev/null)"
  if [ "$state" = "device" ]; then
    if [ -z "$IP" ]; then
      # Prefer wlan0; fall back to any non-loopback, non-cellular inet addr.
      IP="$("$ADB" -s "$SERIAL" shell "ip -4 addr show wlan0 2>/dev/null | grep -oE 'inet [0-9.]+' | head -1 | cut -d' ' -f2" 2>/dev/null | tr -d '\r')"
      if [ -z "$IP" ]; then
        IP="$("$ADB" -s "$SERIAL" shell "ip -4 addr show 2>/dev/null | grep -oE 'inet [0-9.]+' | grep -v '127.0.0.1' | head -1 | cut -d' ' -f2" 2>/dev/null | tr -d '\r')"
      fi
      if [ -n "$IP" ]; then echo "[$i] GOT IP: $IP"; else echo "[$i] online but no IP yet"; fi
    fi
    if [ "$TCPIP_DONE" -eq 0 ]; then
      if "$ADB" -s "$SERIAL" tcpip 5555 2>&1 | grep -q "restarting"; then
        TCPIP_DONE=1
        echo "[$i] tcpip 5555 OK"
      fi
    fi
    if [ -n "$IP" ] && [ "$TCPIP_DONE" -eq 1 ]; then
      echo "DONE: IP=$IP tcpip=5555"
      exit 0
    fi
  fi
  sleep 0.5
done
echo "RESULT IP=$IP TCPIP=$TCPIP_DONE"
[ -n "$IP" ] && [ "$TCPIP_DONE" -eq 1 ]
