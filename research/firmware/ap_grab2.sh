#!/system/bin/sh
# AP grab v2: connect to the doorbell's config AP and (1) fetch /addfs files
# via authenticated static paths, (2) try download.cgi, (3) restore the
# device password and the house Wi-Fi config.
# args: $1 = original device password (Wi-Fi psk is read from the phone's
# saved-network store, never printed).
PWD_ORIG="$1"
PSK=""
log() { echo "[$(date +%H:%M:%S)] $1"; }

# Pull the saved <WIFI_SSID> pre-shared key from the phone's wifi config store.
for cfg in /data/misc/apexdata/com.android.wifi/WifiConfigStore.xml /data/misc/wifi/WifiConfigStore.xml; do
  if [ -f "$cfg" ]; then
    PSK=$(awk '/ConfigKey.*&quot;<WIFI_SSID>&quot;WPA_PSK/{f=1} f&&/PreSharedKey/{print; exit}' "$cfg" \
          | sed -e 's/.*PreSharedKey">//' -e 's/&quot;//g' -e 's/<.*//')
    [ -n "$PSK" ] && break
  fi
done
[ -n "$PSK" ] || log "WARN: could not recover <WIFI_SSID> psk from phone"
log "psk recovered: ${#PSK} chars"

log "polling for @MC-<UID_PREFIX_7> (max 120s)"
FOUND=0
for i in $(seq 1 40); do
  cmd wifi start-scan >/dev/null 2>&1
  sleep 2
  if cmd wifi list-scan-results 2>/dev/null | grep -q "@MC-<UID_PREFIX_7>"; then
    FOUND=1; log "AP seen (scan $i)"; break
  fi
done
[ "$FOUND" = "1" ] || { log "AP never appeared"; exit 1; }

log "connecting..."
cmd wifi connect-network "@MC-<UID_PREFIX_7>" open >/dev/null 2>&1
sleep 6
cmd wifi status 2>/dev/null | grep -q '@MC-<UID_PREFIX_7>' || { log "connect failed"; exit 1; }
log "connected"

CAM="http://<CAMERA_AP_IP>:81"

# Phase 1: authenticated static fetch (web server serves files after Basic auth)
log "phase 1: static fetches"
fetch() { # $1 url-path  $2 out-name
  curl -sS --max-time 25 -u "admin:<VENDOR_DEFAULT_PW>" "$CAM$1" -o "$OUT/$2" -w "  %{http_code} %{size_download}B $1\n" 2>/dev/null
}
fetch /addfs/lib/libpersonDet_inf.so static_libpersonDet_inf.so
fetch /addfs/lib/libjzdl.so static_libjzdl.so
fetch /addfs/lib/libmxu_core.so static_libmxu_core.so
fetch /addfs/lib/libmxu_imgproc.so static_libmxu_imgproc.so
fetch /addfs/lib/libmxu_objdetect.so static_libmxu_objdetect.so
fetch /addfs/lib/libmxu_video.so static_libmxu_video.so
fetch /addfs/lib/libmxu_merge.so static_libmxu_merge.so
fetch /addfs/lib/libmxu_contrib.so static_libmxu_contrib.so
fetch /addfs/lib/libmove_inf.so static_libmove_inf.so
fetch /addfs/personDet.param static_personDet.param
fetch /addfs/personDet.bin static_personDet.bin
fetch /addfs/lib/personDet.param static_lib_personDet.param
fetch /addfs/lib/personDet.bin static_lib_personDet.bin
fetch /addfs/model/personDet.param static_model_personDet.param
fetch /addfs/model/personDet.bin static_model_personDet.bin
fetch /system/www/mls.wav static_mls.wav
fetch /etc/inittab static_inittab

# Phase 2: download.cgi attempts
log "phase 2: download.cgi"
for f in /addfs/lib/libpersonDet_inf.so /addfs/lib/libjzdl.so /addfs/lib/personDet.param /addfs/lib/personDet.bin; do
  n=$(echo "$f" | tr '/' '_')
  curl -sS --max-time 30 -u "admin:<VENDOR_DEFAULT_PW>" "$CAM/download.cgi?path=$f&offset=0&" -o "$OUT/dl_$n" 2>/dev/null
  echo "  dl_$n: $(wc -c < "$OUT/dl_$n")B"
done

# Phase 3: restore device password + house Wi-Fi
log "phase 3: restore config"
curl -sS --max-time 15 "$CAM/set_users.cgi?user3=admin&pwd3=$PWD_ORIG&loginuse=admin&loginpas=<VENDOR_DEFAULT_PW>&" | head -c 100; echo
curl -sS --max-time 15 "$CAM/set_wifi.cgi?ssid=<WIFI_SSID>&channel=0&authtype=3&wpa_psk=$PSK&enable=1&loginuse=admin&loginpas=<VENDOR_DEFAULT_PW>&" | head -c 100; echo

log "phase 4: results"
ls -la $OUT 2>/dev/null | awk '{print $5, $9}' | tail -n +2
for f in "$OUT"/static_*; do
  [ -f "$f" ] || continue
  sz=$(wc -c < "$f")
  if [ "$sz" -gt 0 ]; then
    tp=$(head -c 4 "$f" | od -An -tx1 | tr -d ' \n')
    echo "== $(basename $f) ($sz B) magic=$tp =="
  fi
done
log "done"
