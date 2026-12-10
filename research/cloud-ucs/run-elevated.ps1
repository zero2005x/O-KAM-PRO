# Wrapper: run setup-portproxy.ps1 elevated and capture its output to a log,
# because the elevated process gets its own console that the caller cannot read.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$log  = Join-Path $here "portproxy-setup.log"
"=== run at $(Get-Date -Format o) ===" | Out-File -Encoding utf8 $log
try {
  & (Join-Path $here "setup-portproxy.ps1") *>&1 | Tee-Object -FilePath $log -Append
  "EXIT=0" | Out-File -Encoding utf8 -Append $log
} catch {
  "ERROR: $_" | Out-File -Encoding utf8 -Append $log
  "EXIT=1" | Out-File -Encoding utf8 -Append $log
}
