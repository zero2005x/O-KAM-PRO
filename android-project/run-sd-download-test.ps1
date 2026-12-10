# Headless SD-clip offset-stepped download test.
# Waits for the device, installs, opens a P2P session, runs the stepped
# download, then captures the log, the pulled MP4 and a screenshot.
param(
  [string]$Clip = "20260829155319_100.mp4",
  [long]$Size = 4143442,
  [int]$StepSec = 1,
  [int]$BudgetSec = 300
)
$ErrorActionPreference = "Continue"
$ADB    = "C:\Users\<WIN_USER>\AppData\Local\Android\Sdk\platform-tools\adb.exe"
. "$PSScriptRoot\lib\device.ps1"
$SERIAL = Resolve-OkamSerial -Adb $ADB

$BASE   = "C:\Users\<WIN_USER>\Documents\codebase\O-KAM-PRO"
$APK    = "$BASE\android-project\app\build\outputs\apk\debug\app-debug.apk"
$OUT    = "$BASE\research\analysis"
$CREDS  = Get-Content "$OUT\.okam_test_creds.json" | ConvertFrom-Json

function Wait-Device([int]$TimeoutSec) {
  $deadline = (Get-Date).AddSeconds($TimeoutSec)
  while ((Get-Date) -lt $deadline) {
    if ((& $ADB devices) -match "$SERIAL\s+device") { return $true }
    Start-Sleep -Seconds 2
  }
  return $false
}

Write-Output "== waiting for device =="
if (-not (Wait-Device 1800)) { Write-Output "FAIL: device never came online"; exit 1 }
Write-Output "device online"

Write-Output "== install =="
& $ADB -s $SERIAL install -r $APK

Write-Output "== open P2P session =="
& $ADB -s $SERIAL shell am force-stop com.okampro.replace
& $ADB -s $SERIAL logcat -c
& $ADB -s $SERIAL shell am start -n com.okampro.replace/.MainActivity --es uid $CREDS.uid --es pwd $CREDS.pwd | Out-Null

$authed = $false
for ($i = 0; $i -lt 40; $i++) {
  Start-Sleep -Seconds 3
  if ((& $ADB -s $SERIAL logcat -d -s OKamPro:I MainActivity:I) -match "authenticated") { $authed = $true; break }
}
Write-Output "P2P authenticated = $authed (after $($i*3)s)"
if (-not $authed) {
  & $ADB -s $SERIAL logcat -d -v time -s OKamPro:V P2PClient:V JNIApi:V > "$OUT\sd_offset_download_log.txt"
  Write-Output "FAIL: no P2P session; log at $OUT\sd_offset_download_log.txt"
  exit 1
}

Write-Output "== stepped download: $Clip (size=$Size step=${StepSec}s budget=${BudgetSec}s) =="
& $ADB -s $SERIAL shell am start -n com.okampro.replace/.PlaybackActivity `
    --es download $Clip --el size $Size --ei step $StepSec --ei budget $BudgetSec | Out-Null

$finished = $false
$limit = [int](($BudgetSec + 90) / 5)
for ($i = 0; $i -lt $limit; $i++) {
  Start-Sleep -Seconds 5
  $log = & $ADB -s $SERIAL logcat -d -s Playback:I SdDownload:I
  if ($log -match "download finished") { $finished = $true; break }
  $last = ($log | Select-String "step #" | Select-Object -Last 1)
  if ($last) { Write-Output "  $($last.Line)" }
}
Write-Output "download finished = $finished (after $($i*5)s)"

Write-Output "== capture =="
& $ADB -s $SERIAL logcat -d -v time -s Playback:V SdDownload:V SdMedia:V Mp4Muxer:V VideoFrameAssembler:V P2PClient:V AndroidRuntime:E > "$OUT\sd_offset_download_log.txt"
Write-Output "log lines: $((Get-Content "$OUT\sd_offset_download_log.txt" | Measure-Object -Line).Lines)"

$remote = "/sdcard/Android/data/com.okampro.replace/files/Movies/OKAM_$($Clip -replace '\.mp4$','').mp4"
& $ADB -s $SERIAL pull $remote "$OUT\sd_offset_download.mp4"
if (Test-Path "$OUT\sd_offset_download.mp4") {
  $len = (Get-Item "$OUT\sd_offset_download.mp4").Length
  Write-Output "PULLED: $len bytes of $Size ($([math]::Round(100.0*$len/$Size,1))%)"
}
& $ADB -s $SERIAL exec-out screencap -p > "$OUT\sd_offset_download.png"
Write-Output "DONE"