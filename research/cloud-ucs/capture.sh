#!/bin/bash
# Capture the vendor app's /UCS/video/* requests.
#
# The safety property that was missing last time
# ----------------------------------------------
# Last attempt set the phone's *global* proxy to a tunnel that dropped every
# minute or two. Every app that honours the global proxy then lost internet --
# including, eventually, the app we were trying to observe. The proxy is a
# machine-wide setting and nothing was putting it back.
#
# This version wraps the whole thing in a trap: whatever way this script exits
# (normal finish, timeout, Ctrl-C, adb dropping), the proxy is cleared and the
# tunnel removed first. The dangerous window is bounded by this process.
#
# Route:
#   vendor app -> 127.0.0.1:8081 on the phone
#              -> adb reverse (USB)        <- campus network isolates the two
#              -> Windows 127.0.0.1:8081
#              -> wslrelay -> mitmproxy in WSL
set -u

ADB="/mnt/c/Users/<WIN_USER>/AppData/Local/Android/Sdk/platform-tools/adb.exe"
SER="<SERIAL>"
PORT=8081
CA_HASH="c8750f0d"
SECONDS_TO_WATCH="${1:-240}"

say() { printf '  %s\n' "$*"; }
die() { printf '  \033[31m✗\033[0m %s\n' "$*"; exit 1; }

dev() { timeout 25 "$ADB" -s "$SER" "$@" 2>/dev/null; }

# ---- the guarantee ---------------------------------------------------------
cleanup() {
  say "清除代理與通道（離開路徑一律執行）"
  timeout 30 "$ADB" -s "$SER" shell "settings put global http_proxy :0" >/dev/null 2>&1
  timeout 30 "$ADB" -s "$SER" reverse --remove-all >/dev/null 2>&1
  P=$(timeout 25 "$ADB" -s "$SER" shell "settings get global http_proxy" 2>/dev/null | tr -d '\r')
  say "代理現在 = ${P:-（讀不到）}"
}
trap cleanup EXIT INT TERM

# ---- setup -----------------------------------------------------------------
timeout 30 "$ADB" devices 2>/dev/null | grep -q "$SER" || {
  timeout 40 "$ADB" reconnect >/dev/null 2>&1; sleep 4; }
timeout 30 "$ADB" devices 2>/dev/null | grep -q "$SER" || die "手機不在 adb 裡"
say "✓ 手機在線"

if ! pgrep -x mitmdump >/dev/null; then
  nohup mitmdump --listen-host 0.0.0.0 --listen-port $PORT \
    -s /tmp/mitm-ucs/addon.py > /tmp/mitm-ucs/mitm.out 2>&1 &
  sleep 4
fi
pgrep -x mitmdump >/dev/null && say "✓ mitmdump PID $(pgrep -x mitmdump)" || die "mitmdump 起不來"

dev reverse --remove-all >/dev/null
dev reverse tcp:$PORT tcp:$PORT >/dev/null || die "adb reverse 失敗"
say "✓ adb reverse"

# CA (bind mount; lost on reboot, which is intended)
if ! dev shell "su -c 'ls /system/etc/security/cacerts/$CA_HASH.0'" | grep -q "$CA_HASH"; then
  timeout 60 "$ADB" -s "$SER" push /home/kali/O-KAM-PRO/research/cloud-ucs/okam-ca-bind.sh \
    /data/local/tmp/okam-ca-bind.sh >/dev/null 2>&1
  dev shell "su -c 'sh /data/local/tmp/okam-ca-bind.sh'" >/dev/null
fi
dev shell "su -c 'ls /system/etc/security/cacerts/$CA_HASH.0'" | grep -q "$CA_HASH" \
  && say "✓ 系統 CA" || die "CA 綁定失敗"

# tunnel check BEFORE the proxy goes on -- this is the step that was missing
: > /tmp/mitm-ucs/flows.jsonl
dev shell "curl -s -o /dev/null --max-time 8 --proxy http://127.0.0.1:$PORT http://example.com/" >/dev/null
sleep 2
[ -s /tmp/mitm-ucs/flows.jsonl ] || die "攔截鏈不通，不設代理（避免重演上次的斷網）"
say "✓ 攔截鏈驗證通過"

dev shell "settings put global http_proxy 127.0.0.1:$PORT" >/dev/null
say "✓ 代理已設（離開時會自動清除）"

# The app must be (re)started AFTER the proxy is in place. Flutter's HttpClient
# reads the proxy at construction and never re-reads it, so an app that was
# already open keeps talking directly -- observed: with the app parked on the
# device list before the proxy went on, six minutes of capture produced nine
# requests and none of them from the vendor app. Restarting here makes the
# ordering guaranteed instead of depending on the operator.
APP=com.okampro.oksmart
dev shell "am force-stop $APP" >/dev/null
sleep 3
dev shell "monkey -p $APP -c android.intent.category.LAUNCHER 1" >/dev/null
sleep 10
say "✓ App 已重啟（現在才會讀到代理）"
say ""
say "請在 App 裡：點進相機 →「雲端」→ 點事件讓影片播放"
say ""

# ---- watch -----------------------------------------------------------------
LAST=0
MISS=0
for i in $(seq 1 $((SECONDS_TO_WATCH / 5))); do
  sleep 5
  # self-heal the tunnel; count consecutive misses so we can bail out early
  if ! dev reverse --list | grep -q "$PORT"; then
    dev reverse tcp:$PORT tcp:$PORT >/dev/null
    MISS=$((MISS + 1))
    [ $MISS -ge 6 ] && { say "通道連續失敗 6 次，放棄並還原"; exit 1; }
  else
    MISS=0
  fi

  N=$(wc -l < /tmp/mitm-ucs/flows.jsonl 2>/dev/null || echo 0)
  [ "$N" -le "$LAST" ] && continue
  LAST=$N
  python3 - <<'PYEOF'
import json
seen = set()
try:
    for l in open('/tmp/mitm-ucs/flows.jsonl'):
        try: d = json.loads(l)
        except Exception: continue
        u = d['url']
        if not any(k in u for k in ('eye4', 'okam', 'UCS', 'region')): continue
        k = u.split('?')[0]
        if k in seen: continue
        seen.add(k)
        print(f"  ★ {d['method']} {k}")
        if d.get('req_body'): print(f"      req : {str(d['req_body'])[:260]}")
        print(f"      resp: {str(d.get('resp_body') or '')[:260]}")
except Exception:
    pass
PYEOF
done
say "監看結束"
