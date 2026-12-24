# Ask for the Wi-Fi password, build and upload the EQ-01 desk model. Nothing secret is printed or logged.
param([string]$Port = 'COM3', [string]$Build = (Join-Path $env:TEMP ('eq01-' + [guid]::NewGuid())))
$ErrorActionPreference = 'Stop'
$Host.UI.RawUI.WindowTitle = "EQ-01 ESP32 flash $Port"
$cli = "$env:LOCALAPPDATA\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe"
$secrets = Join-Path $PSScriptRoot 'secrets.h'
$log = Join-Path $PSScriptRoot 'flash.log'
Remove-Item $log -ErrorAction SilentlyContinue
$text = [IO.File]::ReadAllText($secrets)
$name = [regex]::Match($text, 'WIFI_SSID\[\] = "(.*)";').Groups[1].Value
$typed = Read-Host "Password of the Wi-Fi '$name'" -AsSecureString
$plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($typed))
if ($plain.Length -lt 8) { Write-Host 'Wi-Fi passwords have at least 8 characters. Run again.'; 'FLASH_EXIT short' | Out-File -Encoding ascii $log; Start-Sleep 20; exit 1 }
$safe = $plain.Replace('\', '\\').Replace('"', '\"')
$text = [regex]::Replace($text, '(?m)^constexpr char WIFI_PASSWORD\[\] = .*$', { "constexpr char WIFI_PASSWORD[] = `"$safe`";" })
[IO.File]::WriteAllText($secrets, $text, (New-Object Text.UTF8Encoding $false))
$out = $Build
Write-Host 'Building, about one minute...'
$library = Join-Path (Split-Path $PSScriptRoot) 'Repair'
& $cli compile --jobs 0 --fqbn esp32:esp32:esp32 --library $library --build-path $out $PSScriptRoot
$code = $LASTEXITCODE
if ($code -eq 0) { & $cli upload --fqbn esp32:esp32:esp32 --port $Port --input-dir $out $PSScriptRoot; $code = $LASTEXITCODE }
Remove-Item -Recurse -Force $out -ErrorAction SilentlyContinue  # The image contains the password.
"FLASH_EXIT $code" | Out-File -Encoding ascii $log
Write-Host "Finished. Exit code $code"
Start-Sleep 30
