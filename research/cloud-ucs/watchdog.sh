#!/bin/bash
# Keep the interception path alive for as long as it takes the operator to tap
# the right button, without ever leaving the phone stranded.
#
# The coordination problem this solves
# ------------------------------------
# Three attempts failed on timing rather than on technique: the capture window
# opened, the operator was not on the right screen yet, the window closed. The
# obvious fix -- leave the proxy on -- is exactly what broke the phone's
# internet earlier, because the proxy pointed at a tunnel that kept dropping.
#
# So this runs continuously and treats the tunnel as the precondition:
#
#   tunnel up    -> proxy stays on   (safe: traffic has somewhere to go)
#   tunnel down  -> proxy cleared    (immediately; nothing is stranded)
#   tunnel back  -> proxy restored
#
# The invariant is "the proxy is only ever set while the tunnel is verified
# working". That is checked every five seconds.
set -u

ADB="/mnt/c/Users/<WIN_USER>/AppData/Local/Android/Sdk/platform-tools/adb.exe"
SER="<SERIAL>"
PORT=8081
RUNTIME="${1:-1800}"          # 30 minutes by default

LOG=/tmp/mitm-ucs/watchdog.log
: > "$LOG"
say() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*" | tee -a "$LOG"; }

proxy_state=""
alive=0
MISS=0

cleanup() {
  timeout 20 "$ADB" -s "$SER" shell "settings put global http_proxy :0" >/dev/null 2>&1
  timeout 20 "$ADB" -s "$SER" reverse --remove-all >/dev/null 2>&1
  say "看門狗結束，代理已清除"
}
trap cleanup EXIT INT TERM

say "看門狗啟動（${RUNTIME}s）—— 代理只在通道確認可用時才保持開啟"

for i in $(seq 1 $((RUNTIME / 5))); do
  sleep 5

  # --- is the phone there at all? ---
  if ! timeout 20 "$ADB" devices 2>/dev/null | grep -q "$SER[[:space:]]*device"; then
    timeout 30 "$ADB" reconnect >/dev/null 2>&1
    MISS=$((MISS + 1))
    [ "$proxy_state" != "off" ] && {
      timeout 20 "$ADB" -s "$SER" shell "settings put global http_proxy :0" >/dev/null 2>&1
      proxy_state="off"; say "手機離線 → 代理已清除"
    }
    [ $MISS -ge 40 ] && { say "手機連續離線太久，放棄"; exit 1; }
    continue
  fi

  # --- tunnel ---
  if ! timeout 20 "$ADB" -s "$SER" reverse --list 2>/dev/null | grep -q "$PORT"; then
    timeout 20 "$ADB" -s "$SER" reverse tcp:$PORT tcp:$PORT >/dev/null 2>&1
  fi
  if ! timeout 20 "$ADB" -s "$SER" reverse --list 2>/dev/null | grep -q "$PORT"; then
    MISS=$((MISS + 1))
    if [ "$proxy_state" != "off" ]; then
      timeout 20 "$ADB" -s "$SER" shell "settings put global http_proxy :0" >/dev/null 2>&1
      proxy_state="off"; say "通道失效 → 代理已清除（手機可正常上網）"
    fi
    [ $MISS -ge 12 ] && { say "通道反覆失敗，放棄"; exit 1; }
    continue
  fi
  MISS=0

  # --- tunnel works: verify end-to-end before trusting it, then arm the proxy ---
  if [ "$proxy_state" != "on" ]; then
    # Verify by watching the log GROW. Truncating it here (as an earlier version
    # did) destroys everything captured so far every time the tunnel is
    # re-armed -- which is how 212 captured requests were lost mid-run.
    before=$(wc -l < /tmp/mitm-ucs/flows.jsonl 2>/dev/null || echo 0)
    timeout 30 "$ADB" -s "$SER" shell \
      "curl -s -o /dev/null --max-time 6 --proxy http://127.0.0.1:$PORT http://example.com/" >/dev/null 2>&1
    sleep 1
    after=$(wc -l < /tmp/mitm-ucs/flows.jsonl 2>/dev/null || echo 0)
    if [ "$after" -gt "$before" ]; then
      timeout 20 "$ADB" -s "$SER" shell "settings put global http_proxy 127.0.0.1:$PORT" >/dev/null 2>&1
      proxy_state="on"; alive=0
      say "攔截鏈驗證通過 → 代理已開啟。請在 App 按「雲端」"
    fi
  else
    alive=$((alive + 1))
    # periodic re-verification: the reverse entry can exist while the far end is dead
    if [ $((alive % 12)) -eq 0 ]; then
      before=$(wc -l < /tmp/mitm-ucs/flows.jsonl 2>/dev/null || echo 0)
      timeout 30 "$ADB" -s "$SER" shell \
        "curl -s -o /dev/null --max-time 6 --proxy http://127.0.0.1:$PORT http://example.com/" >/dev/null 2>&1
      sleep 1
      after=$(wc -l < /tmp/mitm-ucs/flows.jsonl 2>/dev/null || echo 0)
      if [ "$after" -le "$before" ]; then
        timeout 20 "$ADB" -s "$SER" shell "settings put global http_proxy :0" >/dev/null 2>&1
        proxy_state="off"; say "複驗失敗 → 代理已清除"
      fi
    fi
  fi

  # --- report eye4/UCS traffic as it appears ---
  if [ -s /tmp/mitm-ucs/flows.jsonl ]; then
    python3 - <<'PYEOF' 2>/dev/null | tee -a "$LOG"
import json
for l in open('/tmp/mitm-ucs/flows.jsonl'):
    try: d = json.loads(l)
    except Exception: continue
    u = d['url']
    if not any(k in u for k in ('api.eye4', 'api-gateway', 'region.eye4', '/UCS/')):
        continue
    print(f"  ★ {d['method']} {u[:150]}")
    if d.get('req_body'): print(f"      req : {str(d['req_body'])[:300]}")
    print(f"      resp: {str(d.get('resp_body') or '')[:300]}")
PYEOF
  fi
done
say "看門狗時間到"
