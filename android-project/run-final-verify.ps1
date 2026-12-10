$ErrorActionPreference = "Continue"
$ADB  = "C:\Users\<WIN_USER>\AppData\Local\Android\Sdk\platform-tools\adb.exe"
. "$PSScriptRoot\lib\device.ps1"
$SERIAL = Resolve-OkamSerial -Adb $ADB
$S = $SERIAL

$BASE = "C:\Users\<WIN_USER>\Documents\codebase\O-KAM-PRO"
$APK  = "$BASE\android-project\app\build\outputs\apk\debug\app-debug.apk"
$OUT  = "$BASE\research\analysis"

function Wait-Device([int]$T = 1200) {
  $d = (Get-Date).AddSeconds($T)
  while ((Get-Date) -lt $d) {
    if ((& $ADB devices) -match "$S\s+device") { return $true }
    & $ADB reconnect offline 2>&1 | Out-Null
    Start-Sleep -Seconds 3
  }
  return $false
}

Write-Output "waiting for stable device..."
if (-not (Wait-Device) ) { Write-Output "FAIL: device never stable"; exit 1 }

for ($i = 1; $i -le 25; $i++) {
  if (Wait-Device 300) {
    $r = & $ADB -s $S install -r $APK 2>&1
    if ($r -match "Success") { Write-Output "INSTALLED (attempt $i)"; break }
  }
  Start-Sleep -Seconds 5
}

# Relaunch through the product flow; stored credentials auto sign-in.
if (Wait-Device 300) { & $ADB -s $S shell am force-stop com.okampro.replace | Out-Null }
if (Wait-Device 300) { & $ADB -s $S logcat -c | Out-Null }
if (Wait-Device 300) { & $ADB -s $S shell am start -n com.okampro.replace/.LoginActivity | Out-Null }
Start-Sleep -Seconds 18

# Auto sign-in lands on the device list; tap the first camera.
if (Wait-Device 300) { & $ADB -s $S shell "su -c 'input tap 540 379'" | Out-Null }
Start-Sleep -Seconds 30

if (Wait-Device 300) {
  & $ADB -s $S shell screencap -p /sdcard/_m.png | Out-Null
  & $ADB -s $S pull /sdcard/_m.png "$OUT\product_main_refined_test.png" | Out-Null
  & $ADB -s $S shell rm /sdcard/_m.png | Out-Null
  Write-Output "=== app log ==="
  & $ADB -s $S logcat -d -v time -s OKamPro:I DeviceList:I AuthRepository:I | Select-Object -Last 18
}
Write-Output "DONE"