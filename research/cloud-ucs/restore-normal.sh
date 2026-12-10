#!/bin/bash
# Restore the phone, Windows and this host to normal after the interception work.
#
# Why this is needed now: the phone's global proxy points at 127.0.0.1:8081, which
# is the `adb reverse` tunnel. Every time adb drops, the tunnel disappears and the
# proxy becomes a black hole -- so every app that honours the global proxy loses
# internet. That is the whole symptom. Clearing the proxy restores it.
#
# What this undoes, in the order it matters:
#
#   phone   global http_proxy            -> cleared            (the internet fix)
#           adb reverse tunnel           -> removed
#           bind-mounted CA store        -> unmounted          (ephemeral anyway)
#           APatch/Magisk module         -> deleted
#           pushed temp files            -> deleted
#   windows portproxy + firewall for :8081 -> removed          (needs admin)
#   host    mitmdump                     -> stopped
#
# What it deliberately does NOT touch:
#   * the pre-existing Windows portproxy rules pointing at <OLD_LAN_IP> (the old
#     home LAN from a previous session) -- those are not mine to remove
#   * /tmp/mitm-ucs/flows.jsonl          -- the capture log is kept as evidence
set -u

ADB="/mnt/c/Users/<WIN_USER>/AppData/Local/Android/Sdk/platform-tools/adb.exe"
DEV="<SERIAL>"
CA_HASH="c8750f0d"
WIN_DIR="/mnt/c/Users/<WIN_USER>/Downloads/okam-ucs"

say() { printf '  %s\n' "$*"; }
ok()  { printf '  \033[32m✓\033[0m %s\n' "$*"; }
bad() { printf '  \033[31m✗\033[0m %s\n' "$*"; }

echo "=== 1. 手機 ==="
if timeout 30 "$ADB" devices 2>/dev/null | grep -q "$DEV[[:space:]]*device" \
   || { timeout 40 "$ADB" reconnect >/dev/null 2>&1; sleep 4
        timeout 30 "$ADB" devices 2>/dev/null | grep -q "$DEV[[:space:]]*device"; }; then

  # The one that actually restores internet access.
  timeout 30 "$ADB" -s "$DEV" shell "settings put global http_proxy :0" >/dev/null 2>&1
  CUR=$(timeout 30 "$ADB" -s "$DEV" shell "settings get global http_proxy" 2>/dev/null | tr -d '\r')
  case "$CUR" in
    ":0"|"null"|"") ok "全域代理已清除（=$CUR）" ;;
    *)              bad "代理仍是 $CUR" ;;
  esac

  timeout 30 "$ADB" -s "$DEV" reverse --remove-all >/dev/null 2>&1
  if [ -z "$(timeout 30 "$ADB" -s "$DEV" reverse --list 2>/dev/null | tr -d '\r')" ]; then
    ok "adb reverse 已移除"
  else
    bad "adb reverse 仍在"
  fi

  # Unmount the patched CA store. It is a bind mount, so it also disappears on
  # reboot; unmounting now means the phone is clean immediately.
  timeout 60 "$ADB" -s "$DEV" shell "su -c 'umount /system/etc/security/cacerts'" >/dev/null 2>&1
  if timeout 60 "$ADB" -s "$DEV" shell "su -c 'ls /system/etc/security/cacerts/$CA_HASH.0'" 2>/dev/null \
       | grep -q "$CA_HASH"; then
    bad "憑證仍在系統庫（重開機即消失；或稍後再試 umount）"
  else
    ok "系統憑證庫已還原"
  fi

  # ORDER MATTERS. The CA store is a bind mount whose source is
  # /data/local/tmp/cacerts. Deleting that source while the mount is still
  # active leaves /system/etc/security/cacerts pointing at nothing -- the
  # phone's trust store reads as EMPTY. That happened once, and the symptom
  # (a system store with 0 certificates) does not look like a cleanup bug.
  # Always unmount first, and only then delete the source.
  timeout 60 "$ADB" -s "$DEV" shell "su -c 'umount /system/etc/security/cacerts 2>/dev/null; umount -l /system/etc/security/cacerts 2>/dev/null'" >/dev/null 2>&1
  STORE=$(timeout 30 "$ADB" -s "$DEV" shell "ls /system/etc/security/cacerts 2>/dev/null | wc -l" 2>/dev/null | tr -d '\r')
  if [ "${STORE:-0}" -lt 50 ]; then
    bad "系統憑證庫只有 ${STORE:-0} 張 —— 掛載可能還殘留，先別刪來源"
  else
    ok "系統憑證庫已還原（$STORE 張）"
    timeout 60 "$ADB" -s "$DEV" shell "su -c 'rm -rf /data/adb/modules/okam-mitm /data/local/tmp/cacerts /data/local/tmp/okam-ca.sh /data/local/tmp/okam-ca-bind.sh /sdcard/mitmproxy-ca.crt'" >/dev/null 2>&1
    ok "手機上的暫存檔與模組已刪除"
  fi
  say ""
  say "手機網路應已恢復。若仍未恢復，請手動確認："
  say "  設定 → 網路與網際網路 → Wi-Fi → 目前網路 → 進階 → 代理 → 設為「無」"
else
  bad "手機不在 adb 裡 —— 無法自動還原"
  say ""
  say "**請手動做這一件事，它就能恢復手機上網：**"
  say "  設定 → 網路與網際網路 → Wi-Fi →（目前連的網路）→ 進階 → 代理 → 無"
  say "  或 USB 網路共享／熱點若有開著，關掉它"
fi

echo
echo "=== 2. Windows ==="
if [ -f "$WIN_DIR/run-restore.ps1" ]; then
  say "需要管理員權限移除 portproxy 與防火牆規則"
  say "或以系統管理員執行：$WIN_DIR\\run-restore.ps1"
  say "（手動指令）"
  say "  netsh interface portproxy delete v4tov4 listenaddress=<CAMPUS_IP> listenport=8081"
  say "  Remove-NetFirewallRule -DisplayName okam-ucs-mitm-8081"
fi
rm -f "$WIN_DIR/setup-portproxy.ps1" "$WIN_DIR/run-elevated.ps1" "$WIN_DIR/portproxy-setup.log" 2>/dev/null
rm -f /mnt/c/Users/<WIN_USER>/Downloads/okam-mitm-ca.pem 2>/dev/null
ok "Windows 上複製的腳本與憑證已刪除"

echo
echo "=== 3. 本機 ==="
for pid in $(pgrep -x mitmdump); do kill "$pid" 2>/dev/null; done
sleep 2
if pgrep -x mitmdump >/dev/null; then bad "mitmdump 仍在"; else ok "mitmdump 已停止"; fi

echo
say "攔截紀錄保留在 /tmp/mitm-ucs/flows.jsonl（$(wc -l < /tmp/mitm-ucs/flows.jsonl 2>/dev/null || echo 0) 筆）做為證據"
