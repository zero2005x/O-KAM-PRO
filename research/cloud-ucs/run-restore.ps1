# Elevated wrapper: capture the output where the caller can read it.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$log  = Join-Path $here "restore.log"
& (Join-Path $here "restore-windows.ps1") *>&1 | Out-File -Encoding utf8 $log
"EXIT=$LASTEXITCODE" | Out-File -Encoding utf8 -Append $log
