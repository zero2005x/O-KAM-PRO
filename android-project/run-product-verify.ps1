# Productization verification: login error path + screenshots, resilient to USB drops.
$ErrorActionPreference = "Continue"
$ADB  = "C:\Users\<WIN_USER>\AppData\Local\Android\Sdk\platform-tools\adb.exe"
. "$PSScriptRoot\lib\device.ps1"
$SERIAL = Resolve-OkamSerial -Adb $ADB
$S = $SERIAL

$BASE = "C:\Users\<WIN_USER>\Documents\codebase\O-KAM-PRO"
$APK  = "$BASE\android-project\app\build\outputs\apk\debug\app-debug.apk"
$OUT  = "$BASE\research\analysis"

function Wait-Device([int]$T = 900) {
  $d = (Get-Date).AddSeconds($T)
  while ((Get-Date) -lt $d) {
    if ((& $ADB devices) -match "$S\s+device") { return $true }
    & $ADB reconnect offline 2>&1 | Out-Null
    Start-Sleep -Seconds 3
  }
  return $false
}
function Try-Cmd([string]$d, [scriptblock]$b, [int]$n = 12) {
  for ($i = 1; $i -le $n; $i++) {
    if (Wait-Device) { $r = & $b 2>&1; if ($r -notmatch "device (offline|not found)") { return $r } }
    Start-Sleep -Seconds 4
  }
  Write-Output "[FAIL] $d"; return $null
}
function Shot([string]$name) {
  Try-Cmd "shot $name" { & $ADB -s $S shell screencap -p /sdcard/_v.png } | Out-Null
  Try-Cmd "pull $name" { & $ADB -s $S pull /sdcard/_v.png "$OUT\$name" } | Out-Null
  Try-Cmd "rm" { & $ADB -s $S shell rm /sdcard/_v.png } | Out-Null
}

Try-Cmd "install" { & $ADB -s $S install -r $APK } | Out-Null
Try-Cmd "stop" { & $ADB -s $S shell am force-stop com.okampro.replace } | Out-Null
Try-Cmd "wipe prefs" { & $ADB -s $S shell "su -c 'rm -rf /data/data/com.okampro.replace/shared_prefs'" } | Out-Null
Try-Cmd "clear log" { & $ADB -s $S logcat -c } | Out-Null
Try-Cmd "launch login" { & $ADB -s $S shell am start -n com.okampro.replace/.LoginActivity } | Out-Null
Start-Sleep -Seconds 6
Shot "product_login_test.png"

Write-Output "== entering deliberately invalid credentials =="
Try-Cmd "tap user" { & $ADB -s $S shell "su -c 'input tap 540 1084'" } | Out-Null
Try-Cmd "type user" { & $ADB -s $S shell "su -c 'input text junkuser@example.invalid'" } | Out-Null
Start-Sleep -Seconds 1
Try-Cmd "tap pass" { & $ADB -s $S shell "su -c 'input tap 540 1291'" } | Out-Null
Try-Cmd "type pass" { & $ADB -s $S shell "su -c 'input text badpassword'" } | Out-Null
Start-Sleep -Seconds 1
Try-Cmd "close kbd" { & $ADB -s $S shell "su -c 'input keyevent 111'" } | Out-Null
Start-Sleep -Seconds 1
Try-Cmd "tap signin" { & $ADB -s $S shell "su -c 'input tap 540 1650'" } | Out-Null
Start-Sleep -Seconds 12

Write-Output "== resulting activity =="
Try-Cmd "activity" { & $ADB -s $S shell "dumpsys activity activities | grep mResumedActivity" } | ForEach-Object { Write-Output $_ }
Shot "product_login_error.png"

Write-Output "== app log =="
Try-Cmd "log" { & $ADB -s $S logcat -d -v time -s Login:V AuthRepository:V Eye4Api:V CredentialStore:V DeviceList:V } | ForEach-Object { Write-Output $_ }
Write-Output "DONE"