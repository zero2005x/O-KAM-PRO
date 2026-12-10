#!/usr/bin/env bash
# End-to-end smoke test for okam-hub without a camera.
#
# Starts a moto S3 server, mediamtx (RTSP), an ffmpeg test publisher, and the
# hub; then records a real 4-second clip, snapshots it, uploads both to S3, and
# reads them back through the API. Everything is confined to .cache/.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CACHE="$HERE/.cache"
BIN="$CACHE/bin"
RUN="$CACHE/run"
mkdir -p "$BIN" "$RUN"

for tool in ffmpeg curl python3 ss; do
  command -v "$tool" >/dev/null 2>&1 || { echo "missing required tool: $tool" >&2; exit 1; }
done
ffmpeg -hide_banner -encoders 2>/dev/null | grep -q libx264 || {
  echo "ffmpeg lacks libx264; install a build with x264" >&2; exit 1;
}

if [[ ! -x "$HERE/.venv/bin/python" ]]; then
  python3 -m venv "$HERE/.venv"
  "$HERE/.venv/bin/pip" install -q --upgrade pip
  "$HERE/.venv/bin/pip" install -q -r "$HERE/requirements.txt"
fi
PY="$HERE/.venv/bin/python"

case "$(uname -m)" in
  x86_64|amd64) MTX_ARCH=amd64 ;;
  aarch64|arm64) MTX_ARCH=arm64 ;;
  *) echo "unsupported architecture: $(uname -m)" >&2; exit 1 ;;
esac

if [[ ! -x "$BIN/mediamtx" ]]; then
  MTX_URL="$("$PY" - "$MTX_ARCH" <<'PY'
import json, sys, urllib.request
arch = sys.argv[1]
data = json.load(urllib.request.urlopen(
    "https://api.github.com/repos/bluenviron/mediamtx/releases/latest", timeout=30))
for asset in data["assets"]:
    name = asset["name"]
    if f"linux_{arch}" in name and name.endswith(".tar.gz"):
        print(asset["browser_download_url"])
        break
PY
)"
  [[ -n "$MTX_URL" ]] || { echo "no mediamtx release for $MTX_ARCH" >&2; exit 1; }
  curl -fsSL "$MTX_URL" -o "$CACHE/mediamtx.tgz"
  tar -xzf "$CACHE/mediamtx.tgz" -C "$BIN" mediamtx
  chmod +x "$BIN/mediamtx"
fi

# MinIO no longer publishes a free server binary (dl.min.io returns 410), so the
# smoke test uses moto's standalone S3 server. Production targets R2/B2/MinIO
# through the same boto3 path.
"$PY" -c 'import moto' 2>/dev/null || "$PY" -m pip install -q 'moto[server]>=5'

for port in 8554 8888 8889 9000 8088; do
  if ss -ltn 2>/dev/null | grep -qE ":$port[[:space:]]"; then
    echo "port $port is already in use; stop the other process first" >&2
    exit 1
  fi
done

declare -a PIDS=()
cleanup() {
  status=$?
  for pid in "${PIDS[@]:-}"; do kill "$pid" 2>/dev/null || true; done
  sleep 1
  for pid in "${PIDS[@]:-}"; do kill -9 "$pid" 2>/dev/null || true; done
  exit "$status"
}
trap cleanup EXIT INT TERM

rm -rf "$RUN"
mkdir -p "$RUN/hub"

echo "[1/6] S3 (moto)"
"$PY" -m moto.server -H 127.0.0.1 -p 9000 >"$RUN/s3.log" 2>&1 &
PIDS+=($!)
"$PY" - <<'PY'
import time

import boto3

client = boto3.client(
    "s3", endpoint_url="http://127.0.0.1:9000",
    aws_access_key_id="okam", aws_secret_access_key="okam-secret",
    region_name="us-east-1",
)
for _ in range(60):
    try:
        client.list_buckets()
        print("s3 up")
        break
    except Exception:
        time.sleep(0.5)
else:
    raise SystemExit("s3 did not start")
PY

"$PY" - <<'PY'
import boto3
s3 = boto3.client("s3", endpoint_url="http://127.0.0.1:9000",
                  aws_access_key_id="okam", aws_secret_access_key="okam-secret",
                  region_name="us-east-1")
try:
    s3.create_bucket(Bucket="okam")
except Exception as exc:  # already exists is fine
    if "BucketAlready" not in type(exc).__name__ and "BucketAlready" not in str(exc):
        raise
print("bucket ok")
PY

echo "[2/6] mediamtx + test publisher"
cat > "$RUN/mediamtx.yml" <<'YAML'
logLevel: warn
paths:
  cam1:
YAML
( cd "$RUN" && exec "$BIN/mediamtx" "$RUN/mediamtx.yml" ) >"$RUN/mediamtx.log" 2>&1 &
MTX_PID=$!
PIDS+=("$MTX_PID")
sleep 1

ffmpeg -hide_banner -loglevel error -re \
  -f lavfi -i "testsrc2=size=1280x720:rate=15" \
  -c:v libx264 -preset ultrafast -tune zerolatency -g 15 -pix_fmt yuv420p \
  -an -f rtsp -rtsp_transport tcp rtsp://127.0.0.1:8554/cam1 \
  >"$RUN/publisher.log" 2>&1 &
PUB_PID=$!
PIDS+=("$PUB_PID")
sleep 2
if ! kill -0 "$PUB_PID" 2>/dev/null; then
  echo "test publisher exited; log:" >&2
  cat "$RUN/publisher.log" >&2
  exit 1
fi

echo "[3/6] hub"
cat > "$RUN/config.toml" <<EOF
[hub]
data_dir = "$RUN/hub"
api_token = "smoke-token"
live_base_url = "http://127.0.0.1:8889"

[[cameras]]
id = "cam1"
rtsp_url = "rtsp://127.0.0.1:8554/cam1"

[s3]
endpoint = "http://127.0.0.1:9000"
bucket = "okam"
access_key = "okam"
secret_key = "okam-secret"
region = "us-east-1"
prefix = "smoke"
EOF

"$PY" -m hub serve --config "$RUN/config.toml" --host 127.0.0.1 --port 8088 \
  >"$RUN/hub.log" 2>&1 &
PIDS+=($!)
for _ in $(seq 1 60); do
  curl -fsS http://127.0.0.1:8088/health >/dev/null 2>&1 && break
  sleep 0.5
done
curl -fsS http://127.0.0.1:8088/health | "$PY" -m json.tool

echo "[4/6] record event"
RESP="$(curl -fsS -X POST http://127.0.0.1:8088/events \
  -H 'Authorization: Bearer smoke-token' \
  -H 'Content-Type: application/json' \
  -d '{"camera_id":"cam1","kind":"person","score":0.93,"record_clip":true,"clip_seconds":4,"snapshot":true,"upload":true}')"
echo "$RESP" | "$PY" -m json.tool
EVENT_ID="$(echo "$RESP" | "$PY" -c 'import json,sys; print(json.loads(sys.stdin.read())["id"])')"

# Uploads are queued (a slow S3 must not block the event), so poll for the
# keys instead of expecting them in the POST response.
"$PY" - "$EVENT_ID" <<'PY'
import json, sys, time, urllib.request
event_id = sys.argv[1]
last = {}
for _ in range(40):
    req = urllib.request.Request(
        f"http://127.0.0.1:8088/events/{event_id}",
        headers={"Authorization": "Bearer smoke-token"},
    )
    with urllib.request.urlopen(req, timeout=5) as response:
        last = json.loads(response.read())
    if last.get("s3_clip_key") and last.get("s3_snapshot_key"):
        break
    time.sleep(0.5)
assert last.get("clip_path"), last
assert last.get("snapshot_path"), last
assert last.get("s3_clip_key"), last
assert last.get("s3_snapshot_key"), last
print("event has clip, snapshot and s3 keys")
PY

echo "[5/6] read back"
curl -fsS -H 'Authorization: Bearer smoke-token' \
  "http://127.0.0.1:8088/events/$EVENT_ID/clip" -o "$RUN/clip.mp4"
curl -fsS -H 'Authorization: Bearer smoke-token' \
  "http://127.0.0.1:8088/events/$EVENT_ID/snapshot" -o "$RUN/snapshot.jpg"
[[ -s "$RUN/clip.mp4" ]] || { echo "empty clip" >&2; exit 1; }
[[ -s "$RUN/snapshot.jpg" ]] || { echo "empty snapshot" >&2; exit 1; }

"$PY" - "$RESP" <<'PY'
import json, sys, boto3
ev = json.loads(sys.argv[1])
s3 = boto3.client("s3", endpoint_url="http://127.0.0.1:9000",
                  aws_access_key_id="okam", aws_secret_access_key="okam-secret",
                  region_name="us-east-1")
for key in (ev["s3_clip_key"], ev["s3_snapshot_key"]):
    body = s3.get_object(Bucket="okam", Key=key)["Body"].read()
    assert body, key
    print("s3", key, len(body), "bytes")
PY

curl -fsS -H 'Authorization: Bearer smoke-token' \
  "http://127.0.0.1:8088/events" | "$PY" -m json.tool

echo "[6/6] PASS"
