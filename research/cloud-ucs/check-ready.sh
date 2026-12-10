#!/bin/bash
# Verify everything on this side is ready before touching the phone.
echo "=== mitmproxy ==="
pgrep -x mitmdump >/dev/null && echo "  ✓ 執行中 (PID $(pgrep -x mitmdump))" || echo "  ✗ 未執行：nohup mitmdump --listen-host 0.0.0.0 --listen-port 8081 -s /tmp/mitm-ucs/addon.py &"
ss -tln 2>/dev/null | grep -qw 8081 && echo "  ✓ 監聽 8081" || echo "  ✗ 未監聽 8081"

echo "=== CA（必須是 2026-09-05 那份）==="
FP=$(openssl x509 -in /home/kali/.mitmproxy/mitmproxy-ca-cert.pem -noout -fingerprint -sha256 2>/dev/null | cut -d= -f2)
echo "  ~/.mitmproxy 指紋: $FP"
case "$FP" in
  22:C9:D0:EB:*) echo "  ✓ 與手機可能已信任的那份相符" ;;
  *) echo "  ✗ 不是舊的那份！不要用，會覆蓋手機上的憑證" ;;
esac
cmp -s /home/kali/.mitmproxy/mitmproxy-ca-cert.pem \
       /home/kali/O-KAM-PRO/research/analysis/c8750f0d.0 \
  && echo "  ✓ 與專案裡保存的 c8750f0d.0 位元組相同" \
  || echo "  ✗ 與專案裡保存的不同"

echo "=== Windows 轉 port ==="
powershell.exe -NoProfile -Command "netsh interface portproxy show v4tov4" 2>/dev/null \
  | tr -d '\r' | grep -E "8081" | sed 's/^/  /' || echo "  （沒有 8081 規則）"
WIN=$(powershell.exe -NoProfile -Command "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object {\$_.InterfaceAlias -eq 'Wi-Fi'}).IPAddress" 2>/dev/null | tr -d '\r')
echo "  目前 Wi-Fi IP: $WIN"
powershell.exe -NoProfile -Command "netsh interface portproxy show v4tov4" 2>/dev/null \
  | tr -d '\r' | grep -q "$WIN.*8081" \
  && echo "  ✓ 有對應目前 IP 的規則" \
  || echo "  ✗ 需要以管理員執行 setup-portproxy.ps1"

echo "=== 手機 ==="
ADB="/mnt/c/Users/<WIN_USER>/AppData/Local/Android/Sdk/platform-tools/adb.exe"
timeout 30 $ADB devices 2>/dev/null | tail -n +2 | grep -q device \
  && echo "  ✓ 已連線" || echo "  ✗ 未連線（adb）"
