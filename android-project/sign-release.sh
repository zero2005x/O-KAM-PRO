#!/usr/bin/env bash
# Sign the release APK so it can be installed over the existing app.
#
# WHY THIS IS A SCRIPT AND NOT A gradle signingConfig
# --------------------------------------------------
# The signing key is not a build input -- it is the *identity* of the installed
# app. Android refuses to update an app whose new APK is signed with a different
# key (`INSTALL_FAILED_UPDATE_INCOMPATIBLE`), and the only way out is to
# uninstall, which discards the app's data. That already happened once in this
# project. Keeping the key out of build.gradle.kts means a routine
# `./gradlew assembleRelease` cannot silently produce an uninstallable APK, and
# means the key material never has to sit in a file the build reads by default.
#
# The build therefore stops at an *unsigned* APK and this script applies the
# identity, verifying it against what is actually on the device.
#
# WHAT "RELEASE" MEANS HERE
# -------------------------
# Read docs/APP_SIGNING.md before changing any of the defaults. In short: the
# app currently installed on the phone is signed with the **Android debug key**,
# so updating it in place requires signing with that same debug key. That is a
# deliberate, documented choice with real consequences -- see the doc.
#
# USAGE
# -----
#   android-project/sign-release.sh                      # sign with the resolved key
#   android-project/sign-release.sh --check-only         # say what would happen
#   android-project/sign-release.sh --ks my.jks --ks-alias mykey
#
# Output: app/build/outputs/apk/release/app-release-signed.apk

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

UNSIGNED_DEFAULT="$PROJECT_ROOT/android-project/app/build/outputs/apk/release/app-release-unsigned.apk"
PROPS_FILE="$PROJECT_ROOT/android-project/signing.properties"
PKG="com.okampro.replace"

KS=""
KS_ALIAS=""
KS_PASS=""
KEY_PASS=""
IN=""
OUT=""
CHECK_ONLY=0
DEVICE_CHECK=1

usage() {
    sed -n '2,30p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
    exit "${1:-0}"
}

die() { echo "error: $*" >&2; exit 1; }
note() { printf '  %s\n' "$*"; }

# --- argument parsing ------------------------------------------------------
while [ $# -gt 0 ]; do
    case "$1" in
        --ks)          KS="${2:?--ks needs a path}"; shift 2 ;;
        --ks=*)        KS="${1#*=}"; shift ;;
        --ks-alias)    KS_ALIAS="${2:?--ks-alias needs a name}"; shift 2 ;;
        --ks-alias=*)  KS_ALIAS="${1#*=}"; shift ;;
        --ks-pass)     KS_PASS="${2:?}"; shift 2 ;;
        --ks-pass=*)   KS_PASS="${1#*=}"; shift ;;
        --key-pass)    KEY_PASS="${2:?}"; shift 2 ;;
        --key-pass=*)  KEY_PASS="${1#*=}"; shift ;;
        --in)          IN="${2:?--in needs a path}"; shift 2 ;;
        --in=*)        IN="${1#*=}"; shift ;;
        --out)         OUT="${2:?--out needs a path}"; shift 2 ;;
        --out=*)       OUT="${1#*=}"; shift ;;
        --check-only)  CHECK_ONLY=1; shift ;;
        --no-device-check) DEVICE_CHECK=0; shift ;;
        -h|--help)     usage 0 ;;
        *)             die "unknown argument: $1 (try --help)" ;;
    esac
done

# --- properties file -------------------------------------------------------
# A tiny key=value reader; the file is gitignored and holds the key material's
# location, not the material itself.
prop() {
    [ -f "$PROPS_FILE" ] || return 0
    sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*//p" "$PROPS_FILE" | tail -1
}

# --- tool discovery --------------------------------------------------------
# Prefer a native Linux apksigner; fall back to the jar from any Android SDK
# build-tools (including the Windows one, which is what WSL2 usually has).
JAVA_BIN=""
find_java() {
    if [ -n "$JAVA_BIN" ]; then return 0; fi
    if [ -n "${JAVA_HOME:-}" ] && [ -x "$JAVA_HOME/bin/java" ]; then
        JAVA_BIN="$JAVA_HOME/bin/java"; return 0
    fi
    local cand
    for cand in "$PROJECT_ROOT"/android-project/tools/jdk21/*/bin/java \
                "$PROJECT_ROOT"/android-project/tools/jdk21/current/bin/java; do
        [ -x "$cand" ] && { JAVA_BIN="$cand"; return 0; }
    done
    if command -v java >/dev/null 2>&1; then JAVA_BIN="$(command -v java)"; return 0; fi
    return 1
}

APKSIGNER=()   # command prefix
find_apksigner() {
    if command -v apksigner >/dev/null 2>&1; then
        APKSIGNER=(apksigner); return 0
    fi
    find_java || return 1
    local jar
    for jar in "$PROJECT_ROOT"/android-project/tools/build-tools/*/lib/apksigner.jar \
               /mnt/c/Users/*/AppData/Local/Android/Sdk/build-tools/*/lib/apksigner.jar \
               "${ANDROID_HOME:-/nonexistent}"/build-tools/*/lib/apksigner.jar \
               "${ANDROID_SDK_ROOT:-/nonexistent}"/build-tools/*/lib/apksigner.jar; do
        [ -f "$jar" ] || continue
        APKSIGNER=("$JAVA_BIN" -jar "$jar")
        return 0
    done
    return 1
}

ZIPALIGN=""
find_zipalign() {
    if command -v zipalign >/dev/null 2>&1; then ZIPALIGN="zipalign"; return 0; fi
    local c
    for c in /mnt/c/Users/*/AppData/Local/Android/Sdk/build-tools/*/zipalign.exe \
             "${ANDROID_HOME:-/nonexistent}"/build-tools/*/zipalign*; do
        [ -x "$c" ] && { ZIPALIGN="$c"; return 0; }
    done
    return 1
}
# zipalign.exe is a Windows binary: it cannot resolve Linux paths.
align_path() {
    case "$ZIPALIGN" in
        *.exe) wslpath -w "$1" ;;
        *)     printf '%s\n' "$1" ;;
    esac
}

# --- keystore resolution ---------------------------------------------------
# A node in the candidate list: "path|alias|storepass|keypass".
CANDIDATES=()

# The certificate fingerprint inside a keystore, or empty on failure.
keystore_fingerprint() {
    local ks="$1" alias="$2" pass="$3"
    find_java >/dev/null 2>&1 || return 0
    local kt; kt="$(dirname "$JAVA_BIN")/keytool"
    [ -x "$kt" ] || kt="keytool"
    command -v "$kt" >/dev/null 2>&1 || return 0
    "$kt" -list -v -keystore "$ks" -storepass "$pass" -alias "$alias" 2>/dev/null \
        | tr -d '\r' | sed -n 's/.*SHA256: *//p' | head -1 | tr -d ':' | tr 'A-Z' 'a-z'
}

# Debug keystores are self-describing: standard alias, standard password.
debug_candidate() {
    local ks="$1"
    [ -f "$ks" ] || return 0
    printf '%s|androiddebugkey|android|android' "$ks"
}

add_candidates() {
    # 1. Explicit configuration always wins and is never second-guessed.
    local ex_ks ex_alias ex_pass ex_keypass
    ex_ks="$KS"; ex_alias="$KS_ALIAS"; ex_pass="$KS_PASS"; ex_keypass="$KEY_PASS"
    if [ -n "$ex_ks" ]; then
        case "$ex_ks" in /*) ;; *) ex_ks="$PROJECT_ROOT/$ex_ks" ;; esac
        [ -f "$ex_ks" ] || die "keystore not found: $ex_ks"

        # A debug keystore is self-describing and its credentials are public
        # knowledge, so fill them in rather than making the caller repeat them.
        case "$ex_ks" in
            */debug.keystore)
                [ -n "$ex_alias" ] || ex_alias="androiddebugkey"
                [ -n "$ex_pass" ]  || ex_pass="android"
                ;;
        esac
        [ -n "$ex_alias" ] || die "keystore is not a debug keystore; --ks-alias
       (or ks_alias in $PROPS_FILE) is required"
        [ -n "$ex_pass" ] || die "no keystore password for $ex_ks; use --ks-pass,
       OKAM_KS_PASS, or ks_pass in $PROPS_FILE"

        CANDIDATES+=("$ex_ks|$ex_alias|$ex_pass|${ex_keypass:-$ex_pass}")
        return 0
    fi

    # 2. Otherwise, every debug keystore we can find. There is normally more
    #    than one on a WSL2 host -- the Linux one is created the first time a
    #    build runs, and it is NOT the one the phone's app is signed with.
    #    Picking between them is decided below, against the device.
    local c
    for c in "$HOME/.android/debug.keystore" /mnt/c/Users/*/.android/debug.keystore; do
        local cand; cand="$(debug_candidate "$c")"
        [ -n "$cand" ] && CANDIDATES+=("$cand")
    done
}

resolve_inputs() {
    [ -n "$IN" ] || IN="$UNSIGNED_DEFAULT"
    [ -f "$IN" ] || die "unsigned APK not found: $IN
       Build it first:  (cd android-project && ./gradlew assembleRelease)"

    [ -n "$KS" ]       || KS="$(prop keystore)"
    [ -n "$KS" ]       || KS="${OKAM_KEYSTORE:-}"
    [ -n "$KS_ALIAS" ] || KS_ALIAS="$(prop ks_alias)"
    [ -n "$KS_ALIAS" ] || KS_ALIAS="${OKAM_KS_ALIAS:-}"
    [ -n "$KS_PASS" ]  || KS_PASS="$(prop ks_pass)"
    [ -n "$KS_PASS" ]  || KS_PASS="${OKAM_KS_PASS:-}"
    [ -n "$KEY_PASS" ] || KEY_PASS="$(prop key_pass)"
    [ -n "$KEY_PASS" ] || KEY_PASS="${OKAM_KEY_PASS:-}"

    [ -n "$OUT" ] || OUT="$(dirname "$IN")/app-release-signed.apk"
}

# Choose the candidate that can actually update the installed app.
# Falls back to the sole candidate when there is nothing to compare against.
select_candidate() {
    local installed="$1"
    if [ "${#CANDIDATES[@]}" -eq 0 ]; then
        die "no keystore found. Pass --ks, set OKAM_KEYSTORE, or create
       $PROPS_FILE from signing.properties.example. See docs/APP_SIGNING.md."
    fi

    if [ -n "$installed" ]; then
        local cand ks alias rest fp
        for cand in "${CANDIDATES[@]}"; do
            IFS='|' read -r ks alias rest <<<"$cand"
            fp="$(keystore_fingerprint "$ks" "$alias" "${rest%%|*}")"
            if [ "$fp" = "$installed" ]; then
                CHOSEN="$cand"; CHOSEN_FP="$fp"; CHOSEN_WHY="matches the installed app"
                return 0
            fi
        done
        if [ -n "${KS:-}" ]; then
            # An explicit key was configured; honour it, but compute its
            # fingerprint so the caller can warn that it will not install.
            local eks ealias erest
            IFS='|' read -r eks ealias erest <<<"${CANDIDATES[0]}"
            CHOSEN="${CANDIDATES[0]}"
            CHOSEN_FP="$(keystore_fingerprint "$eks" "$ealias" "${erest%%|*}")"
            CHOSEN_WHY="explicitly configured -- does NOT match the installed app"
            return 0
        fi
        echo "error: none of the ${#CANDIDATES[@]} keystore(s) found can update $PKG." >&2
        echo "       Installed app is signed with SHA-256 $installed" >&2
        for cand in "${CANDIDATES[@]}"; do
            IFS='|' read -r ks alias rest <<<"$cand"
            printf '       %s\n         %s\n' "$ks" \
                "$(keystore_fingerprint "$ks" "$alias" "${rest%%|*}")" >&2
        done
        echo "       Point --ks at the key that signed it. See docs/APP_SIGNING.md." >&2
        exit 1
    fi

    CHOSEN="${CANDIDATES[0]}"
    CHOSEN_FP="$(keystore_fingerprint "$(cut -d'|' -f1 <<<"$CHOSEN")" \
                 "$(cut -d'|' -f2 <<<"$CHOSEN")" "$(cut -d'|' -f3 <<<"$CHOSEN")")"
    CHOSEN_WHY="first of ${#CANDIDATES[@]} candidate(s); no device to check against"
}

# --- the device's current signer ------------------------------------------
# Returns the SHA-256 of the certificate that signed the installed app, or
# empty when it cannot be determined.
installed_fingerprint() {
    local adb="$1" serial="$2"
    local remote tmp apk fp
    remote="$("$adb" -s "$serial" shell pm path "$PKG" 2>/dev/null | tr -d '\r' \
              | sed -n 's/^package://p' | head -1)"
    [ -n "$remote" ] || return 0
    tmp="$(mktemp -d)"
    if "$adb" -s "$serial" pull "$remote" "$tmp/installed.apk" >/dev/null 2>&1; then
        apk="$tmp/installed.apk"
        fp="$("${APKSIGNER[@]}" verify --print-certs "$apk" 2>/dev/null \
              | tr -d '\r' | sed -n 's/.*SHA-256 digest: //p' | head -1)"
        printf '%s' "$fp"
    fi
    rm -rf "$tmp"
}

main() {
    resolve_inputs
    find_apksigner || die "apksigner not found. Install the 'apksigner' package, or point
       ANDROID_HOME at an SDK with build-tools. See docs/APP_SIGNING.md."

    # Find the device and what it is signed with *before* choosing a key: the
    # whole point of the signing key is that it must match, and on a WSL2 host
    # there are usually two debug keystores of which only one matches.
    local serial="" installed="" adb=""
    if [ "$DEVICE_CHECK" -eq 1 ]; then
        # shellcheck source=lib/device.sh
        . "$SCRIPT_DIR/lib/device.sh"
        adb="$(okam_find_adb)"
        # Pick the device that actually has our app, not whichever enumerates
        # first -- this host normally has a second device attached.
        serial="$(okam_find_device_with_package "$adb" "$PKG")"
        if [ -z "$serial" ] && [ -n "${SERIAL:-}" ]; then serial="$SERIAL"; fi
        [ -n "$serial" ] && installed="$(installed_fingerprint "$adb" "$serial")"
    fi

    add_candidates
    select_candidate "$installed"

    local KS_PATH KS_ALIAS_C KS_PASS_C KEY_PASS_C
    IFS='|' read -r KS_PATH KS_ALIAS_C KS_PASS_C KEY_PASS_C <<<"$CHOSEN"

    echo "unsigned APK : $IN"
    echo "keystore     : $KS_PATH"
    echo "alias        : $KS_ALIAS_C"
    if [ -n "$serial" ]; then echo "device       : $serial"; fi
    if [ -n "$installed" ]; then echo "device signer: $installed"; fi
    echo "output       : $OUT"
    echo
    note "keystore: $CHOSEN_WHY"
    if [ "${#CANDIDATES[@]}" -gt 1 ] && [ -z "${KS:-}" ]; then
        note "(${#CANDIDATES[@]} debug keystores exist on this host; the others would"
        note " produce an APK Android refuses to install over the current one)"
    fi

    if [ "$CHECK_ONLY" -eq 1 ]; then
        echo
        note "--check-only: nothing written."
        return 0
    fi

    if [ -n "$installed" ] && [ -n "$CHOSEN_FP" ] && [ "$installed" != "$CHOSEN_FP" ]; then
        echo
        note "!!! DIFFERENT KEY FROM THE INSTALLED APP !!!"
        note "Installing this over $PKG will fail with"
        note "INSTALL_FAILED_UPDATE_INCOMPATIBLE, and recovering means uninstalling,"
        note "which discards the app's data. See docs/APP_SIGNING.md."
    fi

    # WORK is global on purpose: a `local` would be out of scope by the time
    # the EXIT trap fires, and `set -u` turns that into "unbound variable".
    WORK="$(mktemp -d)"
    trap 'rm -rf "$WORK"' EXIT

    # 1. Align. AGP's packageRelease already aligns, so this is normally a
    #    verification rather than a rewrite -- but signing an unaligned APK
    #    produces one Android 11+ will refuse to load its .so files from.
    cp "$IN" "$WORK/unsigned.apk"
    if find_zipalign; then
        echo
        echo "checking alignment"
        if "$ZIPALIGN" -c -v 4 "$(align_path "$WORK/unsigned.apk")" >"$WORK/align.log" 2>&1; then
            note "already 4-byte aligned (nothing to do)"
        else
            note "not aligned; aligning a copy"
            if "$ZIPALIGN" -f -p 4 "$(align_path "$WORK/unsigned.apk")" \
                   "$(align_path "$WORK/aligned.apk")" >/dev/null 2>&1; then
                mv "$WORK/aligned.apk" "$WORK/unsigned.apk"
                note "aligned"
            else
                note "WARNING: zipalign failed; signing the original (AGP output is"
                note "         normally aligned already, so this is usually fine)"
            fi
        fi
    else
        echo
        note "zipalign not found; skipping the alignment check"
    fi

    # 1b. Remove any previous artifact. A run that dies midway then leaves
    #     nothing, rather than something that looks current and is not.
    rm -f "$OUT"

    # 2. Sign.
    echo
    echo "signing"
    "${APKSIGNER[@]}" sign \
        --ks "$KS_PATH" --ks-key-alias "$KS_ALIAS_C" \
        --ks-pass "pass:$KS_PASS_C" --key-pass "pass:$KEY_PASS_C" \
        "$WORK/unsigned.apk" >/dev/null
    note "signed"

    # 3. Verify and report the identity.
    local fp dn
    fp="$("${APKSIGNER[@]}" verify --print-certs "$WORK/unsigned.apk" 2>/dev/null \
          | tr -d '\r' | sed -n 's/.*SHA-256 digest: //p' | head -1 | tr -d ':' | tr 'A-Z' 'a-z')"
    dn="$("${APKSIGNER[@]}" verify --print-certs "$WORK/unsigned.apk" 2>/dev/null \
          | tr -d '\r' | sed -n 's/.*certificate DN: //p' | head -1)"
    [ -n "$fp" ] || die "signing appeared to succeed but the APK does not verify"
    "${APKSIGNER[@]}" verify "$WORK/unsigned.apk" >/dev/null 2>&1 \
        || die "APK failed verification after signing"

    echo
    echo "certificate  : $dn"
    echo "SHA-256      : $fp"

    if [ -n "$installed" ]; then
        echo
        if [ "$installed" = "$fp" ]; then
            note "MATCHES the installed app -- this APK can update it in place."
        else
            note "does NOT match the installed app -- see the warning above."
        fi
    elif [ "$DEVICE_CHECK" -eq 1 ]; then
        echo
        note "no device with $PKG attached; could not confirm this key matches"
        note "the installed app. (adb client: ${adb:-none})"
    fi

    # 4. Move into place last, so a failure above never leaves a half-written
    #    artifact where a later step might pick it up.
    mkdir -p "$(dirname "$OUT")"
    mv "$WORK/unsigned.apk" "$OUT"

    # 5. Read the fingerprint back off the file that is now on disk.
    #
    #    Not paranoia. Writing through a pipe (`sign-release.sh | head`) sends
    #    SIGPIPE to this script the moment the reader exits, and `set -e`
    #    aborts it -- at whatever line it had reached. If that happened before
    #    step 4, the previous artifact stayed where it was, and the next
    #    `adb install` would have installed the OLD build while every line of
    #    output said the new one was signed. Checking the file rather than the
    #    variable is what makes that impossible to miss.
    local on_disk
    on_disk="$("${APKSIGNER[@]}" verify --print-certs "$OUT" 2>/dev/null \
              | tr -d '\r' | sed -n 's/.*SHA-256 digest: //p' | head -1 \
              | tr -d ':' | tr 'A-Z' 'a-z')"
    [ "$on_disk" = "$fp" ] || die "the file at $OUT is signed with $on_disk, not \
the key just used ($fp). A previous artifact is still in place -- the signing \
step above did not finish."
    echo
    echo "wrote: $OUT"
    echo "install:  adb install -r \"$OUT\""
}


main "$@"
