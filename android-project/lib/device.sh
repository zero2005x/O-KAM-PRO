#!/usr/bin/env bash
# Resolve the target Android device serial without hardcoding one.
#
# Sourced by the android-project scripts once they have chosen an adb client
# (they set $ADB first, because under WSL2 the phone belongs to Windows and the
# Windows adb.exe is the one that can see it).
#
# The serial used to be hardcoded in every script in this directory. It is a
# device identifier, and this project's rules forbid committing those -- the
# same reason tools/_*.py and adb-snapshot-*/ are gitignored. Removing it also
# removes a small maintenance cost: the scripts no longer break when the phone
# is replaced.
#
# Nothing changes for the normal case. With exactly one phone attached the
# serial is discovered automatically, so the scripts run exactly as before.
#
# Usage, after $ADB is set:
#
#     . "$SCRIPT_DIR/lib/device.sh"
#     okam_resolve_serial "$ADB" || exit 1
#     "$ADB" -s "$SERIAL" ...
#
# Resolution order, first hit wins:
#
#   1. $SERIAL            -- caller explicitly chose one
#   2. $ANDROID_SERIAL    -- adb's own standard variable, so `adb` commands that
#                            do not go through this helper stay consistent
#   3. the only device in state "device"
#
# An explicit choice always wins, so `SERIAL=xyz ./run-live-test.sh` and
# `ANDROID_SERIAL=xyz adb ...` both keep working.

#: Set by okam_resolve_serial. Declared here so `set -u` callers can reference
#: it without an unbound-variable error if they skip the call by mistake.
SERIAL="${SERIAL:-}"

# Print the adb client to use, honouring $ADB and otherwise preferring the
# Windows adb.exe under WSL2. This is the same selection the run-*.sh scripts
# each carry inline; it lives here so new callers do not add another copy.
#
# Under WSL2 a USB phone belongs to Windows: the Windows adb.exe sees it while
# the Linux adb inside the distro does not (measured 2026-09-11 -- adb.exe
# listed two devices, adb listed none).
okam_find_adb() {
    if [ -n "${ADB:-}" ]; then printf '%s\n' "$ADB"; return 0; fi

    local is_wsl=0
    if [ -n "${WSL_DISTRO_NAME:-}${WSL_INTEROP:-}" ] \
       || grep -qiE 'microsoft|wsl' /proc/version 2>/dev/null; then
        is_wsl=1
    fi

    if [ "$is_wsl" -eq 1 ]; then
        local cand
        for cand in /mnt/c/Users/*/AppData/Local/Android/Sdk/platform-tools/adb.exe \
                    /mnt/c/Android/Sdk/platform-tools/adb.exe \
                    /mnt/c/platform-tools/adb.exe; do
            [ -f "$cand" ] && { printf '%s\n' "$cand"; return 0; }
        done
    fi

    command -v adb >/dev/null 2>&1 && { command -v adb; return 0; }
    printf 'adb\n'
}

# Print the serial of the attached device that has $1 installed, or nothing.
# Needed because this host can have more than one device attached, and the
# scripts want the phone rather than whichever enumerates first.
okam_find_device_with_package() {
    local adb="$1" pkg="$2" d
    # Deliberately unquoted: the command substitution yields one serial per
    # line and the loop needs word splitting. Serials never contain spaces.
    # shellcheck disable=SC2046
    for d in $("$adb" devices 2>/dev/null | tr -d '\r' \
               | awk 'NR > 1 && $2 == "device" { print $1 }'); do
        if "$adb" -s "$d" shell pm path "$pkg" 2>/dev/null | tr -d '\r' | grep -q '^package:'; then
            printf '%s' "$d"
            return 0
        fi
    done
}

okam_resolve_serial() {
    local adb="${1:-adb}"
    local devices count

    if [ -n "${SERIAL:-}" ]; then
        export SERIAL
        return 0
    fi
    if [ -n "${ANDROID_SERIAL:-}" ]; then
        SERIAL="$ANDROID_SERIAL"
        export SERIAL
        return 0
    fi

    # `adb devices` output on the Windows client ends lines with CRLF, so strip
    # CR before matching -- otherwise "device\r" never equals "device".
    # The first line is the "List of devices attached" header.
    devices="$("$adb" devices 2>/dev/null | tr -d '\r' \
        | awk 'NR > 1 && $2 == "device" { print $1 }')" || true

    count="$(printf '%s' "$devices" | grep -c . || true)"

    case "$count" in
        1)
            SERIAL="$devices"
            export SERIAL
            return 0
            ;;
        0)
            {
                echo "error: no Android device in state 'device'."
                echo "       Connect the phone and check:  $adb devices"
                echo "       Under WSL2 remember the Windows client is the one"
                echo "       that sees a USB phone; see docs/MIGRATION_LINUX.md."
                echo "       Or choose one explicitly by setting SERIAL=<serial>."
            } >&2
            return 1
            ;;
        *)
            {
                echo "error: $count devices attached, cannot guess which one."
                printf '       %s\n' $devices
                echo "       Choose one explicitly by setting SERIAL=<serial>."
            } >&2
            return 1
            ;;
    esac
}
