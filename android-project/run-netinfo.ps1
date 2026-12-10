$ErrorActionPreference = "Continue"
$ADB   = "C:\Users\<WIN_USER>\AppData\Local\Android\Sdk\platform-tools\adb.exe"
. "$PSScriptRoot\lib\device.ps1"
$SERIAL = Resolve-OkamSerial -Adb $ADB
$S = $SERIAL

$BASE  = "C:\Users\<WIN_USER>\Documents\codebase\O-KAM-PRO"
$APK   = "$BASE\android-project\app\build\outputs\apk\debug\app-debug.apk"
$OUT   = "$BASE\research\analysis"
$CREDS = Get-Content "$OUT\.okam_test_creds.json" | ConvertFrom-Json

function Wait-Device([int]$T = 900) {
  $d = (Get-Date).AddSeconds($T)
  while ((Get-Date) -lt $d) {
    if ((& $ADB devices) -match "$S\s+device") { return $true }
    & $ADB reconnect offline 2>&1 | Out-Null
    Start-Sleep -Seconds 3
  }
  return $false
}
function Try-Cmd([string]$d, [scriptblock]$b, [int]$n = 10) {
  for ($i = 1; $i -le $n; $i++) {
    if (Wait-Device) { $r = & $b 2>&1; if ($r -notmatch "device (offline|not found)") { Write-Output "[ok] $d"; return $r } }
    Start-Sleep -Seconds 4
  }
  Write-Output "[FAIL] $d"; return $null
}

Try-Cmd "install" { & $ADB -s $S install -r $APK } | Out-Null
Try-Cmd "stop"    { & $ADB -s $S shell am force-stop com.okampro.replace } | Out-Null
Try-Cmd "clear"   { & $ADB -s $S logcat -c } | Out-Null
Try-Cmd "launch"  { & $ADB -s $S shell am start -n com.okampro.replace/.MainActivity --es uid $CREDS.uid --es pwd $CREDS.pwd } | Out-Null

for ($i = 0; $i -lt 30; $i++) {
  Start-Sleep -Seconds 3
  if (Wait-Device 60) { if ((& $ADB -s $S logcat -d -s OKamPro:I 2>&1) -match "authenticated") { Write-Output "authenticated"; break } }
}
Try-Cmd "netinfo" { & $ADB -s $S shell am start -n com.okampro.replace/.PlaybackActivity --es test_mode "netinfo" } | Out-Null
Start-Sleep -Seconds 15
if (Wait-Device 120) {
  & $ADB -s $S logcat -d -v time -s SdMedia:V Telemetry:V > "$OUT\lan_http_probe_log.txt" 2>&1
  Write-Output "=== NETINFO ==="
  Select-String -Path "$OUT\lan_http_probe_log.txt" -Pattern 'netinfo' | ForEach-Object { $_.Line }
}
Write-Output "DONE"