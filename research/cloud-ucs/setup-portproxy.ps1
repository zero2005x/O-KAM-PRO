# Forward <Windows Wi-Fi IP>:8081 -> 127.0.0.1:8081, where WSL2's localhost
# forwarding hands the connection to mitmproxy inside WSL.
#
# WHY 8081 AND NOT 8080
#   8080 is taken on the Windows side: Apache (httpd) listens on 0.0.0.0:8080.
#   The portproxy's connectaddress is 127.0.0.1, so a rule for 8080 reaches
#   Apache, not WSL. 8081 is free and keeps the rule on the WSL-localhost path,
#   which does not depend on the WSL IP (that changes on every WSL restart).
#
# Requires an elevated PowerShell.
$ErrorActionPreference = "Stop"
$port = 8081
$win = (Get-NetIPAddress -AddressFamily IPv4 |
        Where-Object { $_.InterfaceAlias -eq 'Wi-Fi' }).IPAddress
if (-not $win) { Write-Error "No IPv4 on the Wi-Fi adapter"; exit 1 }
Write-Host "Windows Wi-Fi IP : $win"
Write-Host "Forwarding       : ${win}:${port} -> 127.0.0.1:${port}"

$busy = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if ($busy) {
  Write-Warning "Port $port is already in use on Windows; pick another one and match it in mitmdump."
}

netsh interface portproxy delete v4tov4 listenaddress=$win listenport=$port 2>$null | Out-Null
netsh interface portproxy add    v4tov4 listenaddress=$win listenport=$port `
                                        connectaddress=127.0.0.1 connectport=$port
New-NetFirewallRule -DisplayName "okam-ucs-mitm-$port" -Direction Inbound `
  -Action Allow -Protocol TCP -LocalPort $port -ErrorAction SilentlyContinue | Out-Null

Write-Host "`n--- portproxy rules ---"
netsh interface portproxy show v4tov4
Write-Host "`nTo undo:"
Write-Host "  netsh interface portproxy delete v4tov4 listenaddress=$win listenport=$port"
Write-Host "  Remove-NetFirewallRule -DisplayName okam-ucs-mitm-$port"
