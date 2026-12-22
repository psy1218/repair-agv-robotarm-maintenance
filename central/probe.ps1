$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot)
$Host.UI.RawUI.WindowTitle = 'REPAIR - Pi 5 SSH diagnostics (enter password in this window)'
Write-Host 'Read-only Pi 5 checks. Enter your SSH password only at the OpenSSH prompt.'
Get-Content -Raw -Encoding UTF8 central/pi_probe.sh | ssh.exe -T -x -o StrictHostKeyChecking=yes -o ConnectTimeout=8 pi@172.20.10.3 "tr -d '\r' | bash" | Tee-Object -FilePath central/build/pi-probe.log
Write-Host "SSH exit code $LASTEXITCODE"
