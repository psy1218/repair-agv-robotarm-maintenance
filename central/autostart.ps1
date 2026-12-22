# Install or remove the login autostart for a release already on the central Pi.
param([Parameter(Mandatory)][string]$Release, [ValidateSet('on','off')][string]$State = 'on',
      [string]$Target = 'pi@172.20.10.3')
$ErrorActionPreference = 'Stop'
if ($Release -notmatch '^[a-z0-9]+$') { throw 'Release: lowercase letters and digits only' }
Set-Location (Split-Path $PSScriptRoot)
$Host.UI.RawUI.WindowTitle = "REPAIR Pi autostart $Release ($State)"
Write-Host 'Enter the Pi SSH password below. This window can be closed when it finishes.'
$log = "central/build/autostart-$Release.log"
$remote = "cd repair-$Release && tr -d '\r' > central/autostart.sh && bash central/autostart.sh $State 2>&1"
cmd /c "ssh.exe -T -x -o StrictHostKeyChecking=yes -o ConnectTimeout=12 $Target `"$remote`" < central\autostart.sh > $log"
Write-Host "SSH exit code $LASTEXITCODE"
Get-Content $log
