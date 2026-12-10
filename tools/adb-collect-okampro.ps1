[CmdletBinding()]
param(
    [string]$PackageName = 'com.okampro.oksmart',
    [string]$Serial = '',
    [string]$OutputDirectory = ''
)

$ErrorActionPreference = 'Stop'

if (-not (Get-Command adb -ErrorAction SilentlyContinue)) {
    throw '找不到 adb。請先安裝 Android Platform Tools，並確認 adb 已加入 PATH。'
}

$deviceRows = @(& adb devices | Select-Object -Skip 1 | Where-Object { $_ -match '\S' })
$authorizedRows = @($deviceRows | Where-Object { $_ -match '\sdevice$' })

if ([string]::IsNullOrWhiteSpace($Serial)) {
    if ($authorizedRows.Count -eq 0) {
        throw '沒有已授權的 Android 裝置。請解鎖手機、接受 USB 偵錯授權，再執行 adb devices。'
    }
    if ($authorizedRows.Count -gt 1) {
        throw '偵測到多台已授權裝置。請用 -Serial 指定 adb serial。'
    }
    $Serial = ($authorizedRows[0] -split '\s+')[0]
}

$script:AdbPrefix = @('-s', $Serial)

function Invoke-AdbText {
    param([Parameter(Mandatory)][string[]]$Arguments)

    $commandOutput = & adb @script:AdbPrefix @Arguments 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "adb command failed ($LASTEXITCODE): adb $($Arguments -join ' ')`n$($commandOutput -join "`n")"
    }
    return ($commandOutput -join "`n").TrimEnd()
}

if ([string]::IsNullOrWhiteSpace($OutputDirectory)) {
    $runStamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$repoRoot = Split-Path -Parent $PSScriptRoot   # tools/ -> repository root
    $OutputDirectory = Join-Path $repoRoot "adb-snapshot-$runStamp"
}

$resolvedOutputDirectory = [System.IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Path $resolvedOutputDirectory -Force | Out-Null
$utf8NoBom = [System.Text.UTF8Encoding]::new($false)

function Save-Text {
    param(
        [Parameter(Mandatory)][string]$FileName,
        [Parameter(Mandatory)][scriptblock]$Collector
    )

    $targetPath = Join-Path $resolvedOutputDirectory $FileName
    try {
        $collectedText = & $Collector
        [System.IO.File]::WriteAllText($targetPath, "$collectedText`n", $utf8NoBom)
        Write-Host "[OK] $FileName"
    }
    catch {
        $failureText = "COLLECTION FAILED`n$($_.Exception.Message)`n"
        [System.IO.File]::WriteAllText($targetPath, $failureText, $utf8NoBom)
        Write-Warning "[FAILED] $FileName - $($_.Exception.Message)"
    }
}

$summaryCommands = @(
    @{ Label = 'ADB serial'; Arguments = @('get-serialno') },
    @{ Label = 'Manufacturer'; Arguments = @('shell', 'getprop', 'ro.product.manufacturer') },
    @{ Label = 'Brand'; Arguments = @('shell', 'getprop', 'ro.product.brand') },
    @{ Label = 'Model'; Arguments = @('shell', 'getprop', 'ro.product.model') },
    @{ Label = 'Device'; Arguments = @('shell', 'getprop', 'ro.product.device') },
    @{ Label = 'Android'; Arguments = @('shell', 'getprop', 'ro.build.version.release') },
    @{ Label = 'SDK'; Arguments = @('shell', 'getprop', 'ro.build.version.sdk') },
    @{ Label = 'Security patch'; Arguments = @('shell', 'getprop', 'ro.build.version.security_patch') },
    @{ Label = 'Build fingerprint'; Arguments = @('shell', 'getprop', 'ro.build.fingerprint') },
    @{ Label = 'SoC model'; Arguments = @('shell', 'getprop', 'ro.soc.model') },
    @{ Label = 'SoC manufacturer'; Arguments = @('shell', 'getprop', 'ro.soc.manufacturer') },
    @{ Label = 'ABI list'; Arguments = @('shell', 'getprop', 'ro.product.cpu.abilist') },
    @{ Label = 'Kernel'; Arguments = @('shell', 'uname', '-a') },
    @{ Label = 'Screen size'; Arguments = @('shell', 'wm', 'size') },
    @{ Label = 'Screen density'; Arguments = @('shell', 'wm', 'density') },
    @{ Label = 'SELinux'; Arguments = @('shell', 'getenforce') },
    @{ Label = 'Verified boot'; Arguments = @('shell', 'getprop', 'ro.boot.verifiedbootstate') },
    @{ Label = 'Encryption state'; Arguments = @('shell', 'getprop', 'ro.crypto.state') },
    @{ Label = 'Encryption type'; Arguments = @('shell', 'getprop', 'ro.crypto.type') },
    @{ Label = 'Locale'; Arguments = @('shell', 'getprop', 'persist.sys.locale') },
    @{ Label = 'Timezone'; Arguments = @('shell', 'getprop', 'persist.sys.timezone') },
    @{ Label = 'Uptime'; Arguments = @('shell', 'uptime') }
)

Save-Text '00-device-summary.txt' {
    $sections = foreach ($item in $summaryCommands) {
        $value = Invoke-AdbText -Arguments $item.Arguments
        "[$($item.Label)]`n$value"
    }
    $sections -join "`n`n"
}

Save-Text '01-all-properties.txt' { Invoke-AdbText -Arguments @('shell', 'getprop') }
Save-Text '02-cpuinfo.txt' { Invoke-AdbText -Arguments @('shell', 'cat', '/proc/cpuinfo') }
Save-Text '03-meminfo-device.txt' { Invoke-AdbText -Arguments @('shell', 'cat', '/proc/meminfo') }
Save-Text '04-storage.txt' { Invoke-AdbText -Arguments @('shell', 'df', '-h') }
Save-Text '05-battery.txt' { Invoke-AdbText -Arguments @('shell', 'dumpsys', 'battery') }
Save-Text '06-features.txt' { Invoke-AdbText -Arguments @('shell', 'pm', 'list', 'features') }
Save-Text '07-network-addresses.txt' { Invoke-AdbText -Arguments @('shell', 'ip', 'addr') }
Save-Text '08-network-routes.txt' { Invoke-AdbText -Arguments @('shell', 'ip', 'route') }
Save-Text '09-third-party-packages.txt' { Invoke-AdbText -Arguments @('shell', 'cmd', 'package', 'list', 'packages', '-3', '-f', '-U', '-i') }

Save-Text '20-app-package-dump.txt' { Invoke-AdbText -Arguments @('shell', 'dumpsys', 'package', $PackageName) }
Save-Text '21-app-ops.txt' { Invoke-AdbText -Arguments @('shell', 'appops', 'get', $PackageName) }
Save-Text '22-app-paths.txt' { Invoke-AdbText -Arguments @('shell', 'pm', 'path', $PackageName) }
Save-Text '23-app-main-activity.txt' {
    Invoke-AdbText -Arguments @(
        'shell', 'cmd', 'package', 'resolve-activity', '--brief',
        '-a', 'android.intent.action.MAIN',
        '-c', 'android.intent.category.LAUNCHER',
        $PackageName
    )
}
Save-Text '24-app-meminfo.txt' { Invoke-AdbText -Arguments @('shell', 'dumpsys', 'meminfo', $PackageName) }
Save-Text '25-app-activity.txt' { Invoke-AdbText -Arguments @('shell', 'dumpsys', 'activity', 'package', $PackageName) }
Save-Text '26-app-exit-info.txt' { Invoke-AdbText -Arguments @('shell', 'dumpsys', 'activity', 'exit-info', $PackageName) }
Save-Text '27-app-jobs.txt' { Invoke-AdbText -Arguments @('shell', 'dumpsys', 'jobscheduler', $PackageName) }

$packagePaths = Invoke-AdbText -Arguments @('shell', 'pm', 'path', $PackageName)
$baseApkLine = @($packagePaths -split "`n" | Where-Object { $_ -match '/base\.apk$' } | Select-Object -First 1)
if ($baseApkLine.Count -gt 0) {
    $baseApkPath = $baseApkLine[0] -replace '^package:', ''
    $packageDirectory = $baseApkPath -replace '/base\.apk$', ''
    Save-Text '28-app-install-files.txt' { Invoke-AdbText -Arguments @('shell', 'ls', '-lh', $packageDirectory) }
    Save-Text '29-app-install-usage.txt' {
        $usageOutput = & adb @script:AdbPrefix 'shell' 'du' '-h' $packageDirectory 2>&1
        @(
            $usageOutput -join "`n"
            ''
            'Note: a Permission denied line for the oat directory is expected on a non-rooted adb shell; other size lines remain valid.'
        ) -join "`n"
    }
}

$appPid = ''
try {
    $appPid = Invoke-AdbText -Arguments @('shell', 'pidof', $PackageName)
}
catch {
    $appPid = ''
}
Save-Text '30-app-process.txt' {
    $processTable = Invoke-AdbText -Arguments @('shell', 'ps', '-A', '-o', 'USER,PID,PPID,VSZ,RSS,STAT,NAME')
    @($processTable -split "`n" | Where-Object { $_ -match [regex]::Escape($PackageName) }) -join "`n"
}

if (-not [string]::IsNullOrWhiteSpace($appPid)) {
    $primaryPid = ($appPid -split '\s+')[0]
    Save-Text '31-app-logcat-warning-error.txt' {
        Invoke-AdbText -Arguments @('logcat', '-d', "--pid=$primaryPid", '-v', 'threadtime', '-t', '500', '*:W')
    }
}
else {
    [System.IO.File]::WriteAllText(
        (Join-Path $resolvedOutputDirectory '31-app-logcat-warning-error.txt'),
        "App process is not running; PID-scoped logcat was not collected.`n",
        $utf8NoBom
    )
}

$notice = @"
ADB Android / O-KAM-PRO snapshot

Collected at: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')
ADB serial: $Serial
Package: $PackageName

This collector is read-only on the Android device. It does not clear logs, stop the app,
change permissions, copy private app data, or request root access.

Privacy note: raw network output may contain local IP and MAC addresses. Package dumps and
logs can contain environment-specific identifiers. Review files before sharing them.
"@
[System.IO.File]::WriteAllText((Join-Path $resolvedOutputDirectory 'README.txt'), $notice, $utf8NoBom)

Write-Host "`n完成：$resolvedOutputDirectory"
