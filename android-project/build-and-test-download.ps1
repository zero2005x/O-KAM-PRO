<#
  build-and-test-download.ps1  — one-shot: build the replace app with the SD
  download=1 fix, install it, and run a real SD-clip download on the device.

  Run this AFTER a reboot (the reboot clears the resident VPN / virtual-adapter
  WinSock filters that break JDK 17+ NIO and therefore Gradle). The script first
  runs a 2-second NIO self-test and refuses to build if loopback is still broken,
  so you get a clear message instead of a slow Gradle failure.

  Usage (from anywhere):
    powershell -ExecutionPolicy Bypass -File android-project\build-and-test-download.ps1
    ... -Serial emulator-5554                 # target the emulator instead of the phone
    ... -Clip 20260901150109_100.mp4 -Size 3524636   # pick a specific SD clip
    ... -SkipBuild                            # reuse the existing APK

  The clip must exist on the camera's SD card. Pick any name the O-KAM app shows
  under Playback; the default below was seen in the intercepted record list.
#>
[CmdletBinding()]
param(
  [Alias("DeviceId")]
  [string]$Serial   = "",
  [string]$Clip     = "20260902030855_100.mp4",
  [long]  $Size     = 4865572,
  [int]   $StepSec  = 1,
  [int]   $BudgetSec= 300,
  [switch]$SkipBuild
)

$ErrorActionPreference = "Continue"
$BASE   = "C:\Users\<WIN_USER>\Documents\codebase\O-KAM-PRO"
$PROJ   = "$BASE\android-project"
$ADB    = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"

# -Serial still wins when passed; otherwise resolve it.
. "$PSScriptRoot\lib\device.ps1"
if (-not $Serial) { $Serial = Resolve-OkamSerial -Adb $ADB }
$APK    = "$PROJ\app\build\outputs\apk\debug\app-debug.apk"
$OUT    = "$BASE\research\analysis"
$CREDS  = "$OUT\.okam_test_creds.json"
$NIO_TMP= "C:\tmp"

function Section($t) { Write-Host "`n===== $t =====" -ForegroundColor Cyan }

# ---------------------------------------------------------------- JDK discovery
function Get-JavaMajor([string]$javaExe) {
  if (-not (Test-Path $javaExe)) { return 0 }
  $line = (& $javaExe -version 2>&1 | Select-Object -First 1)
  if ($line -match '"(\d+)(?:\.(\d+))?') {
    $maj = [int]$Matches[1]
    if ($maj -eq 1 -and $Matches[2]) { $maj = [int]$Matches[2] }
    return $maj
  }
  return 0
}

function Find-BuildJdk {
  $cands = @()
  if ($env:JAVA_HOME) { $cands += "$env:JAVA_HOME\bin\java.exe" }
  $globs = @(
    "C:\Program Files\Java\*\bin\java.exe",
    "C:\Program Files\Eclipse Adoptium\*\bin\java.exe",
    "C:\Program Files\Microsoft\*\bin\java.exe",
    "C:\Program Files\Zulu\*\bin\java.exe",
    "$env:USERPROFILE\.gradle\jdks\*\bin\java.exe",
    "$PROJ\tools\jdk*\*\bin\java.exe",
    "$PROJ\tools\jdk*\bin\java.exe"
  )
  foreach ($g in $globs) { $cands += (Get-ChildItem $g -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FullName) }
  foreach ($c in ($cands | Select-Object -Unique)) {
    $m = Get-JavaMajor $c
    if ($m -ge 17 -and $m -le 21) { return $c }
  }
  return $null
}

function Install-Jdk21 {
  Section "no JDK 17-21 found — downloading Temurin 21 (one time)"
  $dest = "$PROJ\tools\jdk21"
  New-Item -ItemType Directory -Force -Path $dest | Out-Null
  $zip = "$dest\jdk21.zip"
  $url = "https://api.adoptium.net/v3/binary/latest/21/ga/windows/x64/jdk/hotspot/normal/eclipse?project=jdk"
  Write-Host "downloading $url"
  Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
  Expand-Archive -Path $zip -DestinationPath $dest -Force
  Remove-Item $zip -Force
  $java = Get-ChildItem "$dest\*\bin\java.exe" -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
  return $java
}

# ---------------------------------------------------------------- NIO self-test
function Test-Nio([string]$javaExe) {
  New-Item -ItemType Directory -Force -Path $NIO_TMP | Out-Null
  $src = "$env:TEMP\OkamNioSelftest.java"
@'
import java.nio.channels.Selector;
import java.nio.channels.Pipe;
public class OkamNioSelftest {
  public static void main(String[] a) throws Exception {
    Pipe p = Pipe.open(); Selector s = Selector.open();
    System.out.println("NIO_OK");
    s.close(); p.sink().close(); p.source().close();
  }
}
'@ | Set-Content -Path $src -Encoding ascii
  $r = (& $javaExe "-Djdk.net.unixdomain.tmpdir=$NIO_TMP" $src 2>&1 | Out-String)
  return ($r -match "NIO_OK")
}

# ---------------------------------------------------------------- device helper
function Wait-Device([int]$TimeoutSec) {
  $deadline = (Get-Date).AddSeconds($TimeoutSec)
  while ((Get-Date) -lt $deadline) {
    if ((& $ADB -s $Serial get-state 2>$null) -match "^device$") { return $true }
    Start-Sleep -Seconds 2
  }
  return $false
}

# ============================================================================ #
Section "preflight"
if (-not (Test-Path $ADB))   { Write-Host "adb not found at $ADB" -ForegroundColor Red; exit 1 }
if (-not (Test-Path $CREDS)) { Write-Host "creds not found: $CREDS" -ForegroundColor Red; exit 1 }
$c = Get-Content $CREDS | ConvertFrom-Json
Write-Host "target device : $Serial"
Write-Host "clip          : $Clip ($Size bytes)"

if (-not $SkipBuild) {
  Section "locate build JDK (need 17-21; machine has 11 and 25 which won't work)"
  $java = Find-BuildJdk
  if (-not $java) { $java = Install-Jdk21 }
  if (-not $java) { Write-Host "could not obtain a JDK 17-21" -ForegroundColor Red; exit 1 }
  Write-Host "using JDK: $java (major $(Get-JavaMajor $java))"

  Section "NIO loopback self-test (Gradle needs this)"
  if (-not (Test-Nio $java)) {
    Write-Host "NIO loopback is STILL broken." -ForegroundColor Red
    Write-Host "A VPN / virtual-adapter WinSock filter is intercepting the JVM's" -ForegroundColor Yellow
    Write-Host "loopback pipe. Fix: REBOOT the PC (clears the resident filters)," -ForegroundColor Yellow
    Write-Host "or disable Tailscale + TAP-Windows + VirtualBox/WSL adapters, then" -ForegroundColor Yellow
    Write-Host "reboot. Re-run this script afterwards." -ForegroundColor Yellow
    exit 2
  }
  Write-Host "NIO OK" -ForegroundColor Green

  Section "gradle assembleDebug"
  $env:JAVA_HOME   = (Split-Path (Split-Path $java))
  $env:ANDROID_HOME= "$env:LOCALAPPDATA\Android\Sdk"
  $env:JAVA_TOOL_OPTIONS = (@(
    $env:JAVA_TOOL_OPTIONS
    "-Djdk.net.unixdomain.tmpdir=$NIO_TMP"
  ) | Where-Object { $_ }) -join " "
  Push-Location $PROJ
  & "$PROJ\gradlew.bat" assembleDebug
  $code = $LASTEXITCODE
  Pop-Location
  if ($code -ne 0 -or -not (Test-Path $APK)) { Write-Host "BUILD FAILED (exit $code)" -ForegroundColor Red; exit 1 }
  Write-Host "APK: $APK ($((Get-Item $APK).Length) bytes)" -ForegroundColor Green
}

Section "wait for device"
if (-not (Wait-Device 120)) { Write-Host "device $Serial never came online" -ForegroundColor Red; exit 1 }

Section "install"
& $ADB -s $Serial install -r -g $APK
$installCode = $LASTEXITCODE
if ($installCode -ne 0) {
  Write-Host "install -g was rejected; retrying without runtime-permission grant" -ForegroundColor Yellow
  & $ADB -s $Serial install -r $APK
  $installCode = $LASTEXITCODE
}
if ($installCode -ne 0) {
  Write-Host "INSTALL FAILED (exit $installCode)" -ForegroundColor Red
  exit 1
}

Section "open P2P session"
& $ADB -s $Serial shell am force-stop com.okampro.replace
& $ADB -s $Serial logcat -c
& $ADB -s $Serial shell am start -n com.okampro.replace/.TestHarnessActivity --es uid $c.uid --es pwd $c.pwd | Out-Null
$authed = $false
for ($i = 0; $i -lt 40; $i++) {
  Start-Sleep -Seconds 3
  if ((& $ADB -s $Serial logcat -d -s OKamPro:I MainActivity:I) -match "authenticated") { $authed = $true; break }
}
Write-Host "P2P authenticated = $authed (after $($i*3)s)"
if (-not $authed) {
  & $ADB -s $Serial logcat -d -v time -s OKamPro:V P2PClient:V JNIApi:V > "$OUT\build_test_download_log.txt"
  Write-Host "FAIL: no P2P session; log at $OUT\build_test_download_log.txt" -ForegroundColor Red
  exit 1
}

Section "download $Clip"
& $ADB -s $Serial shell am start -f 0x18000000 -n com.okampro.replace/.TestHarnessActivity `
    --es download $Clip --el size $Size --ei step $StepSec --ei budget $BudgetSec | Out-Null
$finished = $false
$sawEof = $false
$limit = [int](($BudgetSec + 90) / 5)
for ($i = 0; $i -lt $limit; $i++) {
  Start-Sleep -Seconds 5
  $log = & $ADB -s $Serial logcat -d -s Playback:I SdDownload:I
  if ($log -match "camera timeline EOF received") { $sawEof = $true }
  if ($log -match "download finished") { $finished = $true; break }
  $last = ($log | Select-String "recipe '|step #|firstGOP|flowing=" | Select-Object -Last 1)
  if ($last) { Write-Host "  $($last.Line)" }
}
Write-Host "download finished = $finished (after $($i*5)s)"
Write-Host "camera EOF control = $sawEof"

Section "capture + pull"
& $ADB -s $Serial logcat -d -v time -s Playback:V SdDownload:V SdMedia:V Mp4Muxer:V VideoFrameAssembler:V P2PClient:V AndroidRuntime:E > "$OUT\build_test_download_log.txt"
$remote = "/sdcard/Android/data/com.okampro.replace/files/Movies/OKAM_$($Clip -replace '\.mp4$','').mp4"
& $ADB -s $Serial pull $remote "$OUT\build_test_download.mp4"
$downloadOk = $false
if (Test-Path "$OUT\build_test_download.mp4") {
  $len = (Get-Item "$OUT\build_test_download.mp4").Length
  $header = [System.IO.File]::ReadAllBytes("$OUT\build_test_download.mp4")
  $hasFtyp = $header.Length -ge 12 -and
      [System.Text.Encoding]::ASCII.GetString($header, 4, 4) -eq "ftyp"
  $pct = if ($Size -gt 0) { [math]::Round(100.0*$len/$Size,1) } else { 0 }
  Write-Host "PULLED: $len bytes of $Size ($pct%)  ->  $OUT\build_test_download.mp4" -ForegroundColor Green
  Write-Host "MP4 header ftyp = $hasFtyp"
  if ($len -gt 200000 -and $finished -and $sawEof -and $hasFtyp) {
    $downloadOk = $true
    Write-Host "verdict: DOWNLOAD COMPLETE — camera EOF + MP4 ftyp confirmed" -ForegroundColor Green
  } else {
    Write-Host "verdict: incomplete — require camera EOF, download-finished log, >200KB, and MP4 ftyp" -ForegroundColor Yellow
  }
} else {
  Write-Host "no MP4 produced — see $OUT\build_test_download_log.txt" -ForegroundColor Yellow
}
Write-Host "`nlog: $OUT\build_test_download_log.txt"
if (-not $downloadOk) { exit 1 }
