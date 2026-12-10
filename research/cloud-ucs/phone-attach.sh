#!/bin/bash
# Re-establish everything needed for the cloud-video capture, in one command.
#
# Why this exists: the phone drops off adb repeatedly, and every drop loses the
# `adb reverse` tunnel. Re-doing the steps by hand each time wastes the window
# when the phone is actually connected. This runs them in one shot and reports
# exactly what is and is not in place.
#
# The route, for the record:
#
#   vendor app  ->  127.0.0.1:8081 on the phone
#               ->  adb reverse (USB)          <- bypasses campus AP isolation
#               ->  Windows 127.0.0.1:8081
#               ->  wslrelay
#               ->  mitmproxy in WSL
#
# The Windows portproxy/firewall rules set up earlier are NOT used by this path
# (they matter only if the phone ever reaches the PC over the network directly,
# which the campus network currently prevents).
set -u

ADB="/mnt/c/Users/<WIN_USER>/AppData/Local/Android/Sdk/platform-tools/adb.exe"
DEV="<SERIAL>"
PORT=8081
CA_HASH="c8750f0d"
REPO="/home/kali/O-KAM-PRO"

say() { printf '  %s\n' "$*"; }

if ! pgrep -x mitmdump >/dev/null; then
  say "mitmdump 沒在跑，啟動中…"
  nohup mitmdump --listen-host 0.0.0.0 --listen-port $PORT \
    -s /tmp/mitm-ucs/addon.py > /tmp/mitm-ucs/mitm.out 2>&1 &
  sleep 4
fi
pgrep -x mitmdump >/dev/null && say "✓ mitmdump (PID $(pgrep -x mitmdump))" \
                             || { say "✗ mitmdump 起不來"; exit 1; }

# The phone drops into `offline` every minute or two on this cable. `adb
# reconnect` revives it, so try that before giving up.
if ! timeout 30 "$ADB" devices 2>/dev/null | grep -q "$DEV[[:space:]]*device"; then
  say "… 手機不在 device 狀態，嘗試 adb reconnect"
  timeout 40 "$ADB" reconnect >/dev/null 2>&1
  sleep 4
fi
if ! timeout 30 "$ADB" devices 2>/dev/null | grep -q "$DEV[[:space:]]*device"; then
  say "✗ 手機仍不可用（$DEV）"
  timeout 30 "$ADB" devices -l 2>/dev/null | tail -n +2 | sed 's/^/    /'
  say "  請確認：USB 線插好（換一條或換孔）/ 螢幕解鎖 / 無線偵錯開著"
  exit 1
fi
say "✓ 手機已連線"

# 1. reverse tunnel
timeout 30 "$ADB" -s "$DEV" reverse --remove-all >/dev/null 2>&1
if timeout 30 "$ADB" -s "$DEV" reverse tcp:$PORT tcp:$PORT >/dev/null 2>&1; then
  say "✓ adb reverse tcp:$PORT -> tcp:$PORT"
else
  say "✗ adb reverse 失敗"; exit 1
fi

# 2. system CA (bind mount; lost on reboot, which is intended)
if timeout 60 "$ADB" -s "$DEV" shell "su -c 'ls /system/etc/security/cacerts/$CA_HASH.0'" \
     2>/dev/null | grep -q "$CA_HASH"; then
  say "✓ 系統憑證庫已含 mitmproxy CA"
else
  say "… 重新綁定憑證庫"
  timeout 60 "$ADB" -s "$DEV" push /tmp/okam-ca-bind.sh /data/local/tmp/okam-ca-bind.sh >/dev/null 2>&1
  timeout 90 "$ADB" -s "$DEV" shell "su -c 'sh /data/local/tmp/okam-ca-bind.sh'" >/dev/null 2>&1
  if timeout 60 "$ADB" -s "$DEV" shell "su -c 'ls /system/etc/security/cacerts/$CA_HASH.0'" \
       2>/dev/null | grep -q "$CA_HASH"; then
    say "✓ 憑證庫已綁定"
  else
    say "✗ 綁定失敗"; exit 1
  fi
fi

# 3. global proxy
timeout 30 "$ADB" -s "$DEV" shell "settings put global http_proxy 127.0.0.1:$PORT" >/dev/null 2>&1
CUR=$(timeout 30 "$ADB" -s "$DEV" shell "settings get global http_proxy" 2>/dev/null | tr -d '\r')
say "✓ 全域代理 = $CUR"

# 4. end-to-end check
: > /tmp/mitm-ucs/flows.jsonl
timeout 60 "$ADB" -s "$DEV" shell \
  "curl -s -o /dev/null --max-time 8 --proxy http://127.0.0.1:$PORT http://example.com/" >/dev/null 2>&1
sleep 2
if [ -s /tmp/mitm-ucs/flows.jsonl ]; then
  say "✓ 攔截鏈驗證通過（mitmproxy 收到測試請求）"
  say ""
  say "現在請在原廠 App 裡："
  say "  1. 完全關閉 App 再重開（讓它讀到新的代理設定）"
  say "  2. 點進相機 →「雲端」→ 點一個事件讓影片播放"
else
  say "✗ mitmproxy 沒收到測試請求 —— 攔截鏈有問題"
  exit 1
fi
