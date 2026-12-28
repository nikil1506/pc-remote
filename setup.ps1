# One-time setup: start PC Remote at sign-in, start it now, and open the firewall
# to devices on the local subnet only (Windows will ask for admin permission).
$ErrorActionPreference = 'Stop'
$port = 8765
$pythonw = (Get-Command pythonw).Source
$server = Join-Path $PSScriptRoot 'server.py'

$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut(
    (Join-Path ([Environment]::GetFolderPath('Startup')) 'PC Remote.lnk'))
$shortcut.TargetPath = $pythonw
$shortcut.Arguments = "`"$server`""
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.Save()

$rule = "Remove-NetFirewallRule -DisplayName 'PC Remote' -ErrorAction SilentlyContinue; " +
        "New-NetFirewallRule -DisplayName 'PC Remote' -Direction Inbound -Action Allow " +
        "-Protocol TCP -LocalPort $port -RemoteAddress LocalSubnet -Profile Any"
Start-Process powershell -Verb RunAs -Wait -ArgumentList '-NoProfile', '-Command', $rule

Start-Process $pythonw -ArgumentList "`"$server`"" -WorkingDirectory $PSScriptRoot

Start-Sleep -Seconds 1
$config = Get-Content (Join-Path $PSScriptRoot 'config.json') | ConvertFrom-Json
$ip = (Get-NetIPConfiguration | Where-Object IPv4DefaultGateway | Select-Object -First 1).IPv4Address.IPAddress
Write-Host "`nOn your phone (same Wi-Fi) open:  http://${ip}:$port"
Write-Host "PIN:  $($config.pin)"
