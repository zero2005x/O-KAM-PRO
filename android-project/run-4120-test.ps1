# cmd=4120 SD playback-mode investigation, resilient to USB drops.
$ErrorActionPreference = "Continue"
$ADB    = "C:\Users\<WIN_USER>\AppData\Local\Android\Sdk\platform-tools\adb.exe"
. "$PSScriptRoot\lib\device.ps1"
$SERIAL = Resolve-OkamSerial -Adb $ADB
$S = $SERIAL

$BASE   = "C:\Users\<WIN_USER>\Documents\codebase\O-KAM-PRO"
$APK    = "$BASE\android-project\app\build\outputs\apk\debug\app-debug.apk"
$OUT    = "$BASE\research\analysis"
$CLIP   = "20260829155319_100.mp4"
$SIZE   = 4143442
$CREDS  = Get-Content "$OUT\.okam_test_creds.json" | ConvertFrom-Json

function Wait-Device([int]$TimeoutSec = 600) {
  $deadline = (Get-Date).AddSeconds($TimeoutSec)
  while ((Get-Date) -lt $deadline) {
    if ((& $ADB devices) -match "$S\s+device") { return $true }
    & $ADB reconnect offline 2>&1 | Out-Null
    Start-Sleep -Seconds 3
  }
  return $false
}

function Retry([string]$desc, [scriptblock]$block, [int]$tries = 8) {
  for ($i = 1; $i -le $tries; $i++) {
    if (Wait-Device) {
      $r = & $block 2>&1
      if ($LASTEXITCODE -eq 0 -or $r -notmatch "device (offline|not found)") {
        Write-Output "[ok] $desc"; return $r
      }
    }
    Write-Output "[retry $i] $desc"
    Start-Sleep -Seconds 4
  }
  Write-Output "[FAIL] $desc"
  return $null
}

Write-Output "== install =="
Retry "install" { & $ADB -s $S install -r $APK } | Out-Null

Write-Output "== session =="
Retry "force-stop" { & $ADB -s $S shell am force-stop com.okampro.replace } | Out-Null
Retry "logcat clear" { & $ADB -s $S logcat -c } | Out-Null
Retry "launch main" { & $ADB -s $S shell am start -n com.okampro.replace/.MainActivity --es uid $CREDS.uid --es pwd $CREDS.pwd } | Out-Null

$flowing = $false
for ($i = 0; $i -lt 30; $i++) {
  Start-Sleep -Seconds 3
  if (Wait-Device 30) {
    if ((& $ADB -s $S logcat -d -s OKamPro:I 2>&1) -match "VIDEO FLOWING") { $flowing = $true; break }
  }
}
Write-Output "video flowing = $flowing"
if (-not $flowing) { Write-Output "ABORT: no live stream"; exit 1 }

Write-Output "== cmd=4120 investigation =="
Retry "launch investigation" {
  & $ADB -s $S shell am start -n com.okampro.replace/.PlaybackActivity `
      --es test_mode "4120_switch" --es file $CLIP --el size $SIZE
} | Out-Null

for ($i = 0; $i -lt 60; $i++) {
  Start-Sleep -Seconds 6
  if (Wait-Device 30) {
    $log = & $ADB -s $S logcat -d -s Playback:I 2>&1
    if ($log -match "download finished") { Write-Output "COMPLETE after $($i*6)s"; break }
  }
}

Write-Output "== capture =="
if (Wait-Device 120) {
  & $ADB -s $S logcat -d -v time -s P2PClient:V SdMedia:V Playback:V VideoFrameAssembler:V Mp4Muxer:V SdDownload:V > "$OUT\mode_4120_playback_log.txt" 2>&1
  Write-Output "log lines: $((Get-Content "$OUT\mode_4120_playback_log.txt" -ErrorAction SilentlyContinue | Measure-Object -Line).Lines)"
  $remote = "/sdcard/Android/data/com.okampro.replace/files/Movies/OKAM_$($CLIP -replace '\.mp4$','').mp4"
  & $ADB -s $S pull $remote "$OUT\mode_4120_download_test.mp4" 2>&1 | Out-Null
  if (Test-Path "$OUT\mode_4120_download_test.mp4") {
    $len = (Get-Item "$OUT\mode_4120_download_test.mp4").Length
    Write-Output "PULLED $len bytes of $SIZE ($([math]::Round(100.0*$len/$SIZE,1))%)"
  }
}
Write-Output "DONE"