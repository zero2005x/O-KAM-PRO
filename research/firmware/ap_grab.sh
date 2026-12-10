#!/system/bin/sh
# Fast AP grab: poll for @MC-<UID_PREFIX_7>, connect, immediately probe multiple
# file-access routes on the camera web server and save everything.
OUT=/data/local/tmp/addfs
mkdir -p $OUT
log() { echo "[$(date +%H:%M:%S)] $1"; }

log "polling for @MC-<UID_PREFIX_7> (max 150s)"
FOUND=0
for i in $(seq 1 30); do
  cmd wifi start-scan >/dev/null 2>&1
  sleep 3
  if cmd wifi list-scan-results 2>/dev/null | grep -q "@MC-<UID_PREFIX_7>"; then
    FOUND=1; log "AP seen (scan $i)"; break
  fi
done
[ "$FOUND" = "1" ] || { log "AP never appeared"; exit 1; }

log "connecting..."
cmd wifi connect-network "@MC-<UID_PREFIX_7>" open >/dev/null 2>&1
sleep 6
cmd wifi status 2>/dev/null | grep -q '@MC-<UID_PREFIX_7>' || { log "connect failed"; cmd wifi status 2>/dev/null | grep SSID; exit 1; }
log "connected, grabbing files..."

CAM="http://<CAMERA_AP_IP>:81"
A="loginuse=admin&loginpas=<VENDOR_DEFAULT_PW>"

# Route 1: direct static file fetch (webroot may map to /)
curl -sS --max-time 12 "$CAM/addfs/lib/libjzdl.so" -o "$OUT/static_libjzdl.so" 2>/dev/null
curl -sS --max-time 12 "$CAM/system/www/mls.wav" -o "$OUT/static_mls.wav" 2>/dev/null
curl -sS --max-time 12 -u "admin:<VENDOR_DEFAULT_PW>" "$CAM/" -o "$OUT/index.html" 2>/dev/null

# Route 2: download.cgi (inline auth + basic auth variants)
FILES="/addfs/lib/libpersonDet_inf.so /addfs/lib/libjzdl.so /addfs/lib/libmxu_objdetect.so /addfs/lib/personDet.param /addfs/lib/personDet.bin /addfs/personDet.param /addfs/personDet.bin /system/www/mls.wav /etc/inittab"
for f in $FILES; do
  n=$(echo "$f" | tr '/' '_')
  curl -sS --max-time 40 "$CAM/download.cgi?path=$f&offset=0&$A" -o "$OUT/dl_$n" 2>/dev/null
  sleep 0.2
done
# Route 3: login.cgi session then download
curl -sS --max-time 10 "$CAM/login.cgi?loginuse=admin&loginpas=<VENDOR_DEFAULT_PW>&next_url=index.htm" -c "$OUT/cookies.txt" -o "$OUT/login_resp.html" 2>/dev/null
curl -sS --max-time 40 -b "$OUT/cookies.txt" "$CAM/download.cgi?path=/addfs/lib/libpersonDet_inf.so&offset=0&" -o "$OUT/sess_persondet.bin" 2>/dev/null

log "results:"
ls -la $OUT 2>/dev/null | awk '{print $5, $9}' | tail -n +2
for f in $OUT/static_* $OUT/index.html $OUT/dl_* $OUT/sess_*; do
  [ -f "$f" ] || continue
  sz=$(wc -c < "$f")
  [ "$sz" -gt 0 ] 2>/dev/null && { echo "== $f ($sz B) =="; head -c 80 "$f" | od -An -c | head -3; }
done
log "done"
