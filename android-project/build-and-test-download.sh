#!/usr/bin/env bash
#
#   build-and-test-download.sh  — one-shot: build the replace app with the SD
#   download=1 fix, install it, and run a real SD-clip download on the device.
#
#   Run this AFTER a reboot of the host (on Windows the reboot cleared the
#   resident VPN / virtual-adapter WinSock filters that break JDK 17+ NIO and
#   therefore Gradle). The script first runs a 2-second NIO self-test and
#   refuses to build if loopback is still broken, so you get a clear message
#   instead of a slow Gradle failure.
#
#   Usage (from anywhere):
#     bash android-project/build-and-test-download.sh
#     ... -Serial emulator-5554                 # target the emulator instead of the phone
#     ... -Clip 20260901150109_100.mp4 -Size 3524636   # pick a specific SD clip
#     ... -SkipBuild                            # reuse the existing APK
#
#   The clip must exist on the camera's SD card. Pick any name the O-KAM app shows
#   under Playback; the default below was seen in the intercepted record list.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# ------------------------------------------------------------------- parameters
Serial=""          # resolved from $SERIAL/$ANDROID_SERIAL/adb below
Clip="20260902030855_100.mp4"
Size=4865572
StepSec=1
BudgetSec=300
SkipBuild=0

usage() {
  echo "usage: $(basename "$0") [-Serial <adb-serial>] [-Clip <file.mp4>] [-Size <bytes>]"
  echo "       [-StepSec <n>] [-BudgetSec <n>] [-SkipBuild]"
}

while [ $# -gt 0 ]; do
  case "$1" in
    -Serial|--Serial|--serial|-DeviceId|--DeviceId|--device-id)
        Serial="${2:?missing value for $1}"; shift 2 ;;
    -Serial=*|--serial=*|-DeviceId=*|--device-id=*) Serial="${1#*=}"; shift ;;
    -Clip|--Clip|--clip)         Clip="${2:?missing value for $1}"; shift 2 ;;
    -Clip=*|--clip=*)            Clip="${1#*=}"; shift ;;
    -Size|--Size|--size)         Size="${2:?missing value for $1}"; shift 2 ;;
    -Size=*|--size=*)            Size="${1#*=}"; shift ;;
    -StepSec|--StepSec|--step)   StepSec="${2:?missing value for $1}"; shift 2 ;;
    -StepSec=*|--StepSec=*|--step=*) StepSec="${1#*=}"; shift ;;
    -BudgetSec|--BudgetSec|--budget) BudgetSec="${2:?missing value for $1}"; shift 2 ;;
    -BudgetSec=*|--BudgetSec=*|--budget=*) BudgetSec="${1#*=}"; shift ;;
    -SkipBuild|--SkipBuild|--skip-build|--skipbuild) SkipBuild=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

BASE="$PROJECT_ROOT"
PROJ="$BASE/android-project"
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
# -Serial on the command line still wins; only fill in the default.
if [ -z "$Serial" ]; then Serial="$SERIAL"; fi

APK="$PROJ/app/build/outputs/apk/debug/app-debug.apk"
OUT="$BASE/research/analysis"
CREDS="$OUT/.okam_test_creds.json"
NIO_TMP="${TMPDIR:-/tmp}"
JAVA_SRC="${TMPDIR:-/tmp}/OkamNioSelftest.java"
ANDROID_SDK="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-/home/kali/android-sdk}}"

PYTHON="$BASE/.venv-frida/bin/python"
[ -x "$PYTHON" ] || PYTHON="python3"

section() { echo; echo "===== $1 ====="; }

# ---------------------------------------------------------------- JDK discovery
get_java_major() {
  local java_exe="$1" line maj
  if [ ! -e "$java_exe" ]; then echo 0; return 0; fi
  line="$("$java_exe" -version 2>&1 | head -n 1 || true)"
  if [[ "$line" =~ \"([0-9]+)(\.([0-9]+))? ]]; then
    maj="${BASH_REMATCH[1]}"
    if [ "$maj" -eq 1 ] && [ -n "${BASH_REMATCH[3]:-}" ]; then maj="${BASH_REMATCH[3]}"; fi
    echo "$maj"
    return 0
  fi
  echo 0
}

find_build_jdk() {
  local cands=() globs=() g c m seen=" " j
  if [ -n "${JAVA_HOME:-}" ]; then cands+=("$JAVA_HOME/bin/java"); fi
  globs=(
    "/usr/lib/jvm/*/bin/java"
    "/usr/lib/jvm/*/*/bin/java"
    "$HOME/.gradle/jdks/*/bin/java"
    "$PROJ/tools/jdk21/current/bin/java"
    "$PROJ"/tools/jdk*/*/bin/java
    "$PROJ"/tools/jdk*/bin/java
  )
  for g in "${globs[@]}"; do
    for c in $g; do
      if [ -e "$c" ]; then cands+=("$c"); fi
    done
  done
  for c in "${cands[@]:-}"; do
    if [ -z "$c" ]; then continue; fi
    case "$seen" in *" $c "*) continue ;; esac
    seen="$seen$c "
    m="$(get_java_major "$c")"
    if [ "$m" -ge 17 ] && [ "$m" -le 21 ]; then echo "$c"; return 0; fi
  done
  return 1
}

install_jdk21() {
  section "no JDK 17-21 found — downloading Temurin 21 (one time)"
  local dest="$PROJ/tools/jdk21"
  mkdir -p "$dest"
  local tarball="$dest/jdk21.tar.gz"
  local url="https://api.adoptium.net/v3/binary/latest/21/ga/linux/x64/jdk/hotspot/normal/eclipse?project=jdk"
  echo "downloading $url"
  if command -v curl >/dev/null 2>&1; then
    curl -L -o "$tarball" "$url"
  elif command -v wget >/dev/null 2>&1; then
    wget -O "$tarball" "$url"
  else
    echo "neither curl nor wget is available to download the JDK" >&2
    return 1
  fi
  tar -xzf "$tarball" -C "$dest"
  rm -f "$tarball"
  local java
  java="$(find "$dest" -maxdepth 3 -type f -path '*/bin/java' 2>/dev/null | head -n 1 || true)"
  if [ -n "$java" ]; then
    ln -sfn "$(dirname "$(dirname "$java")")" "$dest/current"
    echo "$java"
    return 0
  fi
  return 1
}

# ---------------------------------------------------------------- NIO self-test
test_nio() {
  local java_exe="$1" r
  mkdir -p "$NIO_TMP"
  cat > "$JAVA_SRC" <<'JAVA'
import java.nio.channels.Selector;
import java.nio.channels.Pipe;
public class OkamNioSelftest {
  public static void main(String[] a) throws Exception {
    Pipe p = Pipe.open(); Selector s = Selector.open();
    System.out.println("NIO_OK");
    s.close(); p.sink().close(); p.source().close();
  }
}
JAVA
  r="$("$java_exe" "-Djdk.net.unixdomain.tmpdir=$NIO_TMP" "$JAVA_SRC" 2>&1 || true)"
  if grep -q "NIO_OK" <<<"$r"; then return 0; fi
  return 1
}

# ---------------------------------------------------------------- device helper
wait_device() {
  local timeout_sec="$1"
  local deadline=$(( SECONDS + timeout_sec ))
  while (( SECONDS < deadline )); do
    if "$ADB" -s "$Serial" get-state 2>/dev/null | grep -qE '^device$'; then
      return 0
    fi
    sleep 2
  done
  return 1
}

# ============================================================================ #
section "preflight"
if [ -x "$ADB" ]; then
  :
elif ! command -v "$ADB" >/dev/null 2>&1; then
  echo "adb not found at $ADB"; exit 1
fi
if [ ! -e "$CREDS" ]; then echo "creds not found: $CREDS"; exit 1; fi
CREDS_PARSED="$("$PYTHON" -c 'import json,sys
d = json.load(open(sys.argv[1]))
print(d.get("uid", ""))
print(d.get("pwd", ""))' "$CREDS")" || true
c_uid="$(printf '%s\n' "$CREDS_PARSED" | sed -n '1p')"
c_pwd="$(printf '%s\n' "$CREDS_PARSED" | sed -n '2p')"
echo "target device : $Serial"
echo "clip          : $Clip ($Size bytes)"

if [ "$SkipBuild" -ne 1 ]; then
  section "locate build JDK (need 17-21; machine has 11 and 25 which won't work)"
  java="$(find_build_jdk || true)"
  if [ -z "$java" ]; then java="$(install_jdk21 || true)"; fi
  if [ -z "$java" ]; then echo "could not obtain a JDK 17-21"; exit 1; fi
  echo "using JDK: $java (major $(get_java_major "$java"))"

  section "NIO loopback self-test (Gradle needs this)"
  if ! test_nio "$java"; then
    echo "NIO loopback is STILL broken."
    echo "A VPN / virtual-adapter WinSock filter is intercepting the JVM's"
    echo "loopback pipe. Fix: REBOOT the PC (clears the resident filters),"
    echo "or disable Tailscale + TAP-Windows + VirtualBox/WSL adapters, then"
    echo "reboot. Re-run this script afterwards."
    exit 2
  fi
  echo "NIO OK"

  section "gradle assembleDebug"
  JAVA_HOME="$(dirname "$(dirname "$java")")"
  export JAVA_HOME
  ANDROID_HOME="$ANDROID_SDK"
  export ANDROID_HOME
  JAVA_TOOL_OPTIONS="${JAVA_TOOL_OPTIONS:+$JAVA_TOOL_OPTIONS }-Djdk.net.unixdomain.tmpdir=$NIO_TMP"
  export JAVA_TOOL_OPTIONS
  code=0
  if [ -x "$PROJ/gradlew" ]; then
    ( cd "$PROJ" && ./gradlew assembleDebug ) || code=$?
  else
    ( cd "$PROJ" && bash ./gradlew assembleDebug ) || code=$?
  fi
  if [ "$code" -ne 0 ] || [ ! -e "$APK" ]; then echo "BUILD FAILED (exit $code)"; exit 1; fi
  echo "APK: $APK ($(stat -c %s "$APK") bytes)"
fi

section "wait for device"
if ! wait_device 120; then echo "device $Serial never came online"; exit 1; fi

section "install"
installCode=0
"$ADB" -s "$Serial" install -r -g "$(adbpath "$APK")" || installCode=$?
if [ "$installCode" -ne 0 ]; then
  echo "install -g was rejected; retrying without runtime-permission grant"
  installCode=0
  "$ADB" -s "$Serial" install -r "$(adbpath "$APK")" || installCode=$?
fi
if [ "$installCode" -ne 0 ]; then
  echo "INSTALL FAILED (exit $installCode)"
  exit 1
fi

section "open P2P session"
"$ADB" -s "$Serial" shell am force-stop com.okampro.replace || true
"$ADB" -s "$Serial" logcat -c || true
"$ADB" -s "$Serial" shell am start -n com.okampro.replace/.TestHarnessActivity --es uid "$c_uid" --es pwd "$c_pwd" >/dev/null 2>&1 || true
authed="False"
i=0
for (( i = 0; i < 40; i++ )); do
  sleep 3
  if "$ADB" -s "$Serial" logcat -d -s OKamPro:I MainActivity:I 2>/dev/null | grep -q "authenticated"; then authed="True"; break; fi
done
echo "P2P authenticated = $authed (after $((i*3))s)"
if [ "$authed" != "True" ]; then
  "$ADB" -s "$Serial" logcat -d -v time -s OKamPro:V P2PClient:V JNIApi:V > "$OUT/build_test_download_log.txt" 2>&1 || true
  echo "FAIL: no P2P session; log at $OUT/build_test_download_log.txt"
  exit 1
fi

section "download $Clip"
"$ADB" -s "$Serial" shell am start -f 0x18000000 -n com.okampro.replace/.TestHarnessActivity \
    --es download "$Clip" --el "$Size" --ei step "$StepSec" --ei budget "$BudgetSec" >/dev/null 2>&1 || true
finished="False"
sawEof="False"
limit=$(( (BudgetSec + 90) / 5 ))
i=0
for (( i = 0; i < limit; i++ )); do
  sleep 5
  log="$("$ADB" -s "$Serial" logcat -d -s Playback:I SdDownload:I 2>/dev/null || true)"
  if grep -q "camera timeline EOF received" <<<"$log"; then sawEof="True"; fi
  if grep -q "download finished" <<<"$log"; then finished="True"; break; fi
  last="$(grep -E "recipe '|step #|firstGOP|flowing=" <<<"$log" | tail -n 1 || true)"
  if [ -n "$last" ]; then echo "  $last"; fi
done
echo "download finished = $finished (after $((i*5))s)"
echo "camera EOF control = $sawEof"

section "capture + pull"
"$ADB" -s "$Serial" logcat -d -v time -s Playback:V SdDownload:V SdMedia:V Mp4Muxer:V VideoFrameAssembler:V P2PClient:V AndroidRuntime:E > "$OUT/build_test_download_log.txt" 2>&1 || true
remote="/sdcard/Android/data/com.okampro.replace/files/Movies/OKAM_${Clip%.mp4}.mp4"
"$ADB" -s "$Serial" pull "$remote" "$(adbpath "$OUT/build_test_download.mp4")" || true
downloadOk="False"
if [ -e "$OUT/build_test_download.mp4" ]; then
  len="$(stat -c %s "$OUT/build_test_download.mp4")"
  hasFtyp="False"
  if [ "$len" -ge 12 ]; then
    hdr="$(dd if="$OUT/build_test_download.mp4" bs=1 skip=4 count=4 2>/dev/null || true)"
    if [ "$hdr" = "ftyp" ]; then hasFtyp="True"; fi
  fi
  pct="$(awk -v l="$len" -v s="$Size" 'BEGIN { if (s > 0) printf "%.1f", 100.0*l/s; else printf "0" }')"
  echo "PULLED: $len bytes of $Size ($pct%)  ->  $OUT/build_test_download.mp4"
  echo "MP4 header ftyp = $hasFtyp"
  if [ "$len" -gt 200000 ] && [ "$finished" = "True" ] && [ "$sawEof" = "True" ] && [ "$hasFtyp" = "True" ]; then
    downloadOk="True"
    echo "verdict: DOWNLOAD COMPLETE — camera EOF + MP4 ftyp confirmed"
  else
    echo "verdict: incomplete — require camera EOF, download-finished log, >200KB, and MP4 ftyp"
  fi
else
  echo "no MP4 produced — see $OUT/build_test_download_log.txt"
fi
echo
echo "log: $OUT/build_test_download_log.txt"
if [ "$downloadOk" != "True" ]; then exit 1; fi
