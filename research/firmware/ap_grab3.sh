#!/system/bin/sh
# AP grab v3: fastest possible in-window collection + restore.
# $1 = original device password
PWD_ORIG="$1"
OUT=/data/local/tmp/addfs
mkdir -p $OUT
log() { echo "[$(date +%H:%M:%S)] $1"; }
PSK=$(awk '/ConfigKey.*&quot;<WIFI_SSID>&quot;WPA_PSK/{f=1} f&&/PreSharedKey/{print; exit}' /data/misc/apexdata/com.android.wifi/WifiConfigStore.xml | sed -e 's/.*PreSharedKey">//' -e 's/&quot;//g' -e 's/<.*//')

log "polling (max 90s)"
for i in $(seq 1 30); do
  cmd wifi start-scan >/dev/null 2>&1
  sleep 2
  cmd wifi list-scan-results 2>/dev/null | grep -q "@MC-<UID_PREFIX_7>" && { log "AP seen"; break; }
done
cmd wifi connect-network "@MC-<UID_PREFIX_7>" open >/dev/null 2>&1
sleep 5
cmd wifi status 2>/dev/null | grep -q '@MC-<UID_PREFIX_7>' || { log "connect failed"; exit 1; }
log "connected"

CAM="http://<CAMERA_AP_IP>:81"
B="-u admin:<VENDOR_DEFAULT_PW>"

log "== probe webroot =="
curl -sS --max-time 8 -L $B "$CAM/" -o "$OUT/idx.html" -w "  / -> %{http_code} %{size_download}B url=%{url_effective}\n"
curl -sS --max-time 8 $B "$CAM/mls.wav" -o "$OUT/mls.wav" -w "  /mls.wav -> %{http_code} %{size_download}B\n"
curl -sS --max-time 8 $B "$CAM/index.htm" -o "$OUT/index.htm" -w "  /index.htm -> %{http_code} %{size_download}B\n"

log "== logs =="
curl -sS --max-time 10 "$CAM/get_log.cgi?loginuse=admin&loginpas=<VENDOR_DEFAULT_PW>" -o "$OUT/log.txt" -w "  get_log -> %{http_code} %{size_download}B\n"

log "== status =="
curl -sS --max-time 10 "$CAM/get_status.cgi?loginuse=admin&loginpas=<VENDOR_DEFAULT_PW>" -o "$OUT/status.txt" -w "  get_status -> %{http_code} %{size_download}B\n"

log "== trans_cmd probes =="
for c in "cmd=2135&command=1&" "cmd=2135&command=0&file=/addfs/lib/libjzdl.so&" "cmd=2138&command=1&" "cmd=2201&command=1&"; do
  curl -sS --max-time 8 "$CAM/trans_cmd_string.cgi?$c&loginuse=admin&loginpas=<VENDOR_DEFAULT_PW>" -o "$OUT/tc_$(echo $c | md5sum | cut -c1-6).txt" -w "  $c -> %{http_code} %{size_download}B\n"
done

log "== download.cgi one more + error log check =="
curl -sS --max-time 15 $B "$CAM/download.cgi?path=/addfs/lib/libjzdl.so&offset=0&" -o "$OUT/dl_jzdl.bin" -w "  download -> %{http_code} %{size_download}B\n"
sleep 2
curl -sS --max-time 10 "$CAM/get_log.cgi?loginuse=admin&loginpas=<VENDOR_DEFAULT_PW>" -o "$OUT/log2.txt" -w "  get_log2 -> %{http_code} %{size_download}B\n"

log "== restore config =="
curl -sS --max-time 12 "$CAM/set_users.cgi?user3=admin&pwd3=$PWD_ORIG&loginuse=admin&loginpas=<VENDOR_DEFAULT_PW>&" -o "$OUT/restore1.txt" -w "  set_users -> %{http_code} %{size_download}B\n"
curl -sS --max-time 12 "$CAM/set_wifi.cgi?ssid=<WIFI_SSID>&channel=0&authtype=3&wpa_psk=$PSK&enable=1&loginuse=admin&loginpas=<VENDOR_DEFAULT_PW>&" -o "$OUT/restore2.txt" -w "  set_wifi -> %{http_code} %{size_download}B\n"

log "== results =="
for f in "$OUT"/idx.html "$OUT"/mls.wav "$OUT"/index.htm "$OUT"/log.txt "$OUT"/log2.txt "$OUT"/dl_jzdl.bin "$OUT"/restore1.txt "$OUT"/restore2.txt; do
  [ -f "$f" ] && echo "  $(basename $f): $(wc -c < $f)B"
done
echo "--- log.txt ---"; head -c 1500 "$OUT/log.txt" 2>/dev/null
echo "--- log2.txt ---"; head -c 800 "$OUT/log2.txt" 2>/dev/null
echo "--- restore1/2 ---"; cat "$OUT/restore1.txt" "$OUT/restore2.txt" 2>/dev/null
log done
