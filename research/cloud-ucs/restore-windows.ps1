# Remove the portproxy and firewall rule added for the interception work.
# Requires an elevated PowerShell; both operations touch machine-wide state.
#
# Deliberately NOT touched: the pre-existing portproxy rules that point at
# <OLD_LAN_IP> (the old home LAN from an earlier session). Those are not mine
# to remove -- if you want them gone, delete them by hand.
$port = 8081
$win = (Get-NetIPAddress -AddressFamily IPv4 |
        Where-Object { $_.InterfaceAlias -eq 'Wi-Fi' }).IPAddress
Write-Host "Windows Wi-Fi IP: $win"

if ($win) {
  netsh interface portproxy delete v4tov4 listenaddress=$win listenport=$port 2>$null | Out-Null
  Write-Host "Removed portproxy rule for ${win}:${port}"
}
Remove-NetFirewallRule -DisplayName "okam-ucs-mitm-$port" -ErrorAction SilentlyContinue
Write-Host "Removed firewall rule okam-ucs-mitm-$port"

Write-Host "`n--- remaining portproxy rules ---"
netsh interface portproxy show v4tov4
Write-Host "`n--- remaining okam firewall rules ---"
$left = Get-NetFirewallRule -DisplayName "okam-ucs-*" -ErrorAction SilentlyContinue
if ($left) { $left | ForEach-Object { Write-Host ("  " + $_.DisplayName) } }
else { Write-Host "  (none)" }
