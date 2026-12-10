#!/system/bin/sh
# AP-mode extraction flow (run on phone via su).
# Stage 1: wait for the camera's AP "<AP_SSID>" to appear, connect, then
# pull /addfs files over the AP HTTP server (<CAMERA_AP_IP>:81).
# Stage 2: restore the house Wi-Fi (set_wifi via AP HTTP) or reboot.
OUT=/data/local/tmp/apmode
mkdir -p $OUT
AP_SSID="<AP_SSID>"
AP_KEY="<AP_PASSWORD>"
CAM="http://<CAMERA_AP_IP>:81"

log() { echo "[$(date +%H:%M:%S)] $1"; }

# Wait up to 6 minutes for the AP
log "waiting for AP $AP_SSID ..."
for i in $(seq 1 72); do
  cmd wifi start-scan >/dev/null 2>&1
  sleep 4
  if cmd wifi list-scan-results 2>/dev/null | grep -q "$AP_SSID"; then
    log "AP seen after $i scans"
    break
  fi
done

log "connecting to $AP_SSID ..."
cmd wifi connect-network "$AP_SSID" wpa2 "$AP_KEY" 2>&1 | head -1
sleep 8
cmd wifi status 2>/dev/null | grep -E "Wifi is|SSID" | head -3
ip -4 addr show wlan0 | grep inet | head -1

# Auth: try loginuse/loginpas inline; the web server may also want Basic auth.
# The device password is supplied by the caller via $P2PPWD.
AUTH="loginuse=admin&loginpas=$P2PPWD"
log "testing HTTP: get_status.cgi"
curl -sS --max-time 10 "$CAM/get_status.cgi?$AUTH" | head -c 200
echo

# Enumerate candidate files; HTTP download.cgi returns the file or an
# error body (unlike the blind P2P ack), so existence is verifiable.
FILES="
/addfs/lib/libpersonDet_inf.so
/addfs/lib/libjzdl.so
/addfs/lib/libmxu_core.so
/addfs/lib/libmxu_imgproc.so
/addfs/lib/libmxu_objdetect.so
/addfs/lib/libmxu_video.so
/addfs/lib/libmxu_merge.so
/addfs/lib/libmxu_contrib.so
/addfs/lib/libmove_inf.so
/addfs/lib/personDet.param
/addfs/lib/personDet.bin
/addfs/personDet.param
/addfs/personDet.bin
/addfs/model/personDet.param
/addfs/model/personDet.bin
/addfs/lib/humanDetect.param
/addfs/lib/humanDetect.bin
/addfs/humanDetect.param
/addfs/humanDetect.bin
/system/www/mls.wav
"

for f in $FILES; do
  name=$(echo "$f" | tr '/' '_')
  log "GET $f"
  curl -sS --max-time 60 "$CAM/download.cgi?path=$f&offset=0&$AUTH" -o "$OUT/$name" 2>/dev/null
  sz=$(wc -c < "$OUT/$name" 2>/dev/null)
  head -c 48 "$OUT/$name" | od -An -tx1 | tr -d '\n'
  echo "  [$sz bytes]"
  sleep 0.3
done
log "files in $OUT:"
ls -la $OUT
