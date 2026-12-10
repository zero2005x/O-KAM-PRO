#!/usr/bin/env bash
# ADB Android / O-KAM-PRO read-only snapshot collector (bash port of adb-collect-okampro.ps1).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# This collector lives in tools/ and snapshots the repository root, so the root
# is one level up -- the same derivation android-project/run-final-verify.sh
# uses. Before 2026-09-25 the script sat at the root and used SCRIPT_DIR itself,
# which would have written snapshots into tools/ after the move.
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

PackageName='com.okampro.oksmart'
Serial=''
OutputDirectory=''

usage() {
  echo "usage: $(basename "$0") [-PackageName <pkg>] [-Serial <adb-serial>] [-OutputDirectory <dir>]"
}

while [ $# -gt 0 ]; do
  case "$1" in
    -PackageName|--PackageName|--package-name) PackageName="${2:?missing value for $1}"; shift 2 ;;
    -PackageName=*|--package-name=*)           PackageName="${1#*=}"; shift ;;
    -Serial|--Serial|--serial)                 Serial="${2:?missing value for $1}"; shift 2 ;;
    -Serial=*|--serial=*)                      Serial="${1#*=}"; shift ;;
    -OutputDirectory|--OutputDirectory|--output-directory)
        OutputDirectory="${2:?missing value for $1}"; shift 2 ;;
    -OutputDirectory=*|--output-directory=*)   OutputDirectory="${1#*=}"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

fail() { echo "$1" >&2; exit 1; }

if [ ! -x "$ADB" ] && ! command -v "$ADB" >/dev/null 2>&1; then
  fail "找不到 adb 用戶端（$ADB）。請安裝 Android Platform Tools，或設定 ADB=<路徑>。"
fi

device_rows_raw="$("$ADB" devices | tail -n +2 | grep -E '[^[:space:]]' || true)"
authorized_rows="$(grep -E '[[:space:]]device$' <<<"$device_rows_raw" || true)"
authorized_count=0
if [ -n "$authorized_rows" ]; then
  authorized_count="$(grep -cE '[[:space:]]device$' <<<"$device_rows_raw" || true)"
fi

if [ -z "$Serial" ]; then
  if [ "$authorized_count" -eq 0 ]; then
    fail '沒有已授權的 Android 裝置。請解鎖手機、接受 USB 偵錯授權，再執行 adb devices。'
  fi
  if [ "$authorized_count" -gt 1 ]; then
    fail '偵測到多台已授權裝置。請用 -Serial 指定 adb serial。'
  fi
  Serial="$(awk '{print $1}' <<<"$authorized_rows" | head -n 1)"
fi

ADB_PREFIX=(-s "$Serial")

invoke_adb_text() {
  local out rc
  out="$("$ADB" "${ADB_PREFIX[@]}" "$@" 2>&1)" && rc=0 || rc=$?
  if [ "$rc" -ne 0 ]; then
    printf 'adb command failed (%s): adb %s\n%s' "$rc" "$*" "$out" >&2
    return 1
  fi
  # TrimEnd: drop all trailing whitespace, like .NET String.TrimEnd()
  while [ -n "$out" ] && [[ "$out" == *[[:space:]] ]]; do
    out="${out%?}"
  done
  printf '%s' "$out"
}

if [ -z "$OutputDirectory" ]; then
  run_stamp="$(date +%Y%m%d-%H%M%S)"
  OutputDirectory="$PROJECT_ROOT/adb-snapshot-$run_stamp"
fi

resolved_output_directory="$(realpath -m -- "$OutputDirectory")"
mkdir -p "$resolved_output_directory"

save_text() {
  local file_name="$1" collector="$2"
  local target="$resolved_output_directory/$file_name"
  local err_file rc collected
  err_file="$(mktemp)"
  collected="$("$collector" 2>"$err_file")" && rc=0 || rc=$?
  if [ "$rc" -eq 0 ]; then
    printf '%s\n' "$collected" > "$target"
    echo "[OK] $file_name"
  else
    printf 'COLLECTION FAILED\n%s\n' "$(cat "$err_file")" > "$target"
    echo "WARNING: [FAILED] $file_name - $(cat "$err_file")" >&2
  fi
  rm -f "$err_file"
}

# ------------------------------------------------------------------ collectors
SUMMARY_LABELS=(
  'ADB serial' 'Manufacturer' 'Brand' 'Model' 'Device' 'Android' 'SDK'
  'Security patch' 'Build fingerprint' 'SoC model' 'SoC manufacturer' 'ABI list'
  'Kernel' 'Screen size' 'Screen density' 'SELinux' 'Verified boot'
  'Encryption state' 'Encryption type' 'Locale' 'Timezone' 'Uptime'
)
SUMMARY_ARGS=(
  'get-serialno'
  'shell getprop ro.product.manufacturer'
  'shell getprop ro.product.brand'
  'shell getprop ro.product.model'
  'shell getprop ro.product.device'
  'shell getprop ro.build.version.release'
  'shell getprop ro.build.version.sdk'
  'shell getprop ro.build.version.security_patch'
  'shell getprop ro.build.fingerprint'
  'shell getprop ro.soc.model'
  'shell getprop ro.soc.manufacturer'
  'shell getprop ro.product.cpu.abilist'
  'shell uname -a'
  'shell wm size'
  'shell wm density'
  'shell getenforce'
  'shell getprop ro.boot.verifiedbootstate'
  'shell getprop ro.crypto.state'
  'shell getprop ro.crypto.type'
  'shell getprop persist.sys.locale'
  'shell getprop persist.sys.timezone'
  'shell uptime'
)

collect_00_device_summary() {
  local out='' i label value
  for i in "${!SUMMARY_LABELS[@]}"; do
    label="${SUMMARY_LABELS[$i]}"
    # shellcheck disable=SC2086  # SUMMARY_ARGS holds simple, space-free adb arguments
    value="$(invoke_adb_text ${SUMMARY_ARGS[$i]})" || return 1
    if [ -n "$out" ]; then out+=$'\n\n'; fi
    out+="[$label]"$'\n'"$value"
  done
  printf '%s' "$out"
}

collect_01_all_properties()      { invoke_adb_text shell getprop; }
collect_02_cpuinfo()             { invoke_adb_text shell cat /proc/cpuinfo; }
collect_03_meminfo_device()      { invoke_adb_text shell cat /proc/meminfo; }
collect_04_storage()             { invoke_adb_text shell df -h; }
collect_05_battery()             { invoke_adb_text shell dumpsys battery; }
collect_06_features()            { invoke_adb_text shell pm list features; }
collect_07_network_addresses()   { invoke_adb_text shell ip addr; }
collect_08_network_routes()      { invoke_adb_text shell ip route; }
collect_09_third_party_packages() { invoke_adb_text shell cmd package list packages -3 -f -U -i; }

collect_20_app_package_dump()    { invoke_adb_text shell dumpsys package "$PackageName"; }
collect_21_app_ops()             { invoke_adb_text shell appops get "$PackageName"; }
collect_22_app_paths()           { invoke_adb_text shell pm path "$PackageName"; }
collect_23_app_main_activity() {
  invoke_adb_text shell cmd package resolve-activity --brief \
    -a android.intent.action.MAIN \
    -c android.intent.category.LAUNCHER \
    "$PackageName"
}

collect_24_app_meminfo()         { invoke_adb_text shell dumpsys meminfo "$PackageName"; }
collect_25_app_activity()        { invoke_adb_text shell dumpsys activity package "$PackageName"; }
collect_26_app_exit_info()       { invoke_adb_text shell dumpsys activity exit-info "$PackageName"; }
collect_27_app_jobs()            { invoke_adb_text shell dumpsys jobscheduler "$PackageName"; }

PACKAGE_DIRECTORY=''
collect_28_app_install_files()   { invoke_adb_text shell ls -lh "$PACKAGE_DIRECTORY"; }
collect_29_app_install_usage() {
  local usage_output
  usage_output="$("$ADB" "${ADB_PREFIX[@]}" shell du -h "$PACKAGE_DIRECTORY" 2>&1 || true)"
  printf '%s\n\n%s' "$usage_output" \
    'Note: a Permission denied line for the oat directory is expected on a non-rooted adb shell; other size lines remain valid.'
}

collect_30_app_process() {
  local process_table
  process_table="$(invoke_adb_text shell ps -A -o USER,PID,PPID,VSZ,RSS,STAT,NAME)" || return 1
  grep -F "$PackageName" <<<"$process_table" || true
}

PRIMARY_PID=''
collect_31_app_logcat_warning_error() {
  invoke_adb_text logcat -d "--pid=$PRIMARY_PID" -v threadtime -t 500 '*:W'
}

# ----------------------------------------------------------------- collection
save_text '00-device-summary.txt' collect_00_device_summary
save_text '01-all-properties.txt' collect_01_all_properties
save_text '02-cpuinfo.txt' collect_02_cpuinfo
save_text '03-meminfo-device.txt' collect_03_meminfo_device
save_text '04-storage.txt' collect_04_storage
save_text '05-battery.txt' collect_05_battery
save_text '06-features.txt' collect_06_features
save_text '07-network-addresses.txt' collect_07_network_addresses
save_text '08-network-routes.txt' collect_08_network_routes
save_text '09-third-party-packages.txt' collect_09_third_party_packages

save_text '20-app-package-dump.txt' collect_20_app_package_dump
save_text '21-app-ops.txt' collect_21_app_ops
save_text '22-app-paths.txt' collect_22_app_paths
save_text '23-app-main-activity.txt' collect_23_app_main_activity
save_text '24-app-meminfo.txt' collect_24_app_meminfo
save_text '25-app-activity.txt' collect_25_app_activity
save_text '26-app-exit-info.txt' collect_26_app_exit_info
save_text '27-app-jobs.txt' collect_27_app_jobs

package_paths="$(invoke_adb_text shell pm path "$PackageName")"
base_apk_line="$(grep -E '/base\.apk$' <<<"$package_paths" | head -n 1 || true)"
if [ -n "$base_apk_line" ]; then
  base_apk_path="${base_apk_line#package:}"
  PACKAGE_DIRECTORY="${base_apk_path%/base.apk}"
  save_text '28-app-install-files.txt' collect_28_app_install_files
  save_text '29-app-install-usage.txt' collect_29_app_install_usage
fi

app_pid=''
app_pid="$(invoke_adb_text shell pidof "$PackageName" 2>/dev/null)" || app_pid=''

save_text '30-app-process.txt' collect_30_app_process

if [ -n "${app_pid//[[:space:]]/}" ]; then
  PRIMARY_PID="$(awk '{print $1}' <<<"$app_pid")"
  save_text '31-app-logcat-warning-error.txt' collect_31_app_logcat_warning_error
else
  printf 'App process is not running; PID-scoped logcat was not collected.\n' \
    > "$resolved_output_directory/31-app-logcat-warning-error.txt"
fi

notice="ADB Android / O-KAM-PRO snapshot

Collected at: $(date '+%Y-%m-%d %H:%M:%S %:z')
ADB serial: $Serial
Package: $PackageName

This collector is read-only on the Android device. It does not clear logs, stop the app,
change permissions, copy private app data, or request root access.

Privacy note: raw network output may contain local IP and MAC addresses. Package dumps and
logs can contain environment-specific identifiers. Review files before sharing them."
printf '%s' "$notice" > "$resolved_output_directory/README.txt"

echo
echo "完成：$resolved_output_directory"
