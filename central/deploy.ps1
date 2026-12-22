# Send a new release to the central Pi and start it on the local LCD.
# Password is typed only at the OpenSSH prompt. Existing releases on the Pi are kept.
param([Parameter(Mandatory)][string]$Release, [ValidateSet('demo','mqtt')][string]$Mode = 'mqtt',
      [string]$Target = 'pi@172.20.10.3', [int]$Web = 18766, [int]$Mqtt = 18886)
$ErrorActionPreference = 'Stop'
if ($Release -notmatch '^[a-z0-9]+$') { throw 'Release: lowercase letters and digits only' }
Set-Location (Split-Path $PSScriptRoot)
$Host.UI.RawUI.WindowTitle = "REPAIR Pi LCD deploy $Release ($Mode)"
$pack = "central/build/central-$Release.tar.gz"
New-Item -ItemType Directory -Force central/build | Out-Null
if (-not (Test-Path $pack)) { & central/.venv/Scripts/python.exe -B central/package_pi.py $pack }
Write-Host "Enter the Pi SSH password below. Keep this window open: it carries the PC to Pi tunnel."
$dir = "repair-$Release"
$remote = "mkdir -m 700 $dir && cd $dir && tar -xzf - && bash central/launch_pi.sh $Mode 2>&1 && sleep 14400"
$log = "central/build/deploy-$Release.log"
cmd /c "ssh.exe -T -x -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o StrictHostKeyChecking=yes -o ConnectTimeout=12 -L 127.0.0.1:${Web}:127.0.0.1:8765 -L 127.0.0.1:${Mqtt}:127.0.0.1:1883 $Target `"$remote`" < $pack > $log"
Write-Host "SSH exit code $LASTEXITCODE. Log: $log"
