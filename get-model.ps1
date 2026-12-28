# Downloads the offline wake-phrase model (Vosk) that the Android app bundles.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$name = 'vosk-model-small-en-us-0.15'
$assets = Join-Path $PSScriptRoot 'app\android\app\src\main\assets'
$target = Join-Path $assets 'model-en-us'
if (Test-Path $target) { Write-Host "Model already present"; return }
$zip = Join-Path $env:TEMP "$name.zip"
Invoke-WebRequest "https://alphacephei.com/vosk/models/$name.zip" -OutFile $zip
New-Item -ItemType Directory -Force $assets | Out-Null
Expand-Archive $zip $assets -Force
Rename-Item (Join-Path $assets $name) 'model-en-us'
Set-Content (Join-Path $target 'uuid') $name -Encoding ascii
