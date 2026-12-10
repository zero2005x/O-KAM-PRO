# Resolve the target Android device serial without hardcoding one.
#
# PowerShell counterpart of lib/device.sh, which documents the reasoning in
# full. In short: the serial is a device identifier, this project's rules
# forbid committing those, and removing it also stops the scripts breaking when
# the phone is replaced.
#
# Dot-source it, then call Resolve-OkamSerial:
#
#     . "$PSScriptRoot\lib\device.ps1"
#     $S = Resolve-OkamSerial -Adb $ADB
#
# Resolution order, first hit wins:
#   1. $env:SERIAL          -- caller explicitly chose one
#   2. $env:ANDROID_SERIAL  -- adb's own standard variable
#   3. the only device in state "device"

function Resolve-OkamSerial {
    param(
        [Parameter(Mandatory = $true)][string]$Adb
    )

    if ($env:SERIAL)         { return $env:SERIAL }
    if ($env:ANDROID_SERIAL) { return $env:ANDROID_SERIAL }

    $devices = @(
        & $Adb devices 2>$null |
            Select-Object -Skip 1 |
            Where-Object { $_ -match '\sdevice$' } |
            ForEach-Object { ($_ -split '\s+')[0] }
    )

    switch ($devices.Count) {
        1 { return $devices[0] }
        0 {
            throw ("no Android device in state 'device'. Connect the phone and " +
                   "check: $Adb devices.  Under WSL2 the Windows adb.exe is the " +
                   "one that sees a USB phone.  Or pick one: `$env:SERIAL='<serial>'")
        }
        default {
            throw ("$($devices.Count) devices attached, cannot guess which one: " +
                   "$($devices -join ', ').  Pick one: `$env:SERIAL='<serial>'")
        }
    }
}
