# Start Twiggy Genie locally and expose it over a free, no-expiration
# Cloudflare quick tunnel. The tunnel URL changes on every restart; this
# script reads the current URL and configures CORS/MCP origins accordingly.
param(
    [string]$DatasetDir = '',
    [string]$AppDir = '',
    [string]$FrontendOrigins = '',
    [string]$LogDir = ''
)

$ErrorActionPreference = 'Stop'
if (-not $AppDir) { $AppDir = $PSScriptRoot }
if (-not $LogDir) { $LogDir = Join-Path $env:TEMP 'opencode' }
if (-not $DatasetDir) {
    $DatasetDir = if ($env:TWIGGY_DATA_DIR) { $env:TWIGGY_DATA_DIR } else { 'C:\Users\Administrator\Documents\GitHub\twiggy_genie_v1' }
}
if ($FrontendOrigins) { $env:TWIGGY_FRONTEND_ORIGINS = $FrontendOrigins }
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$cloudflared = Join-Path $env:LOCALAPPDATA 'twiggy-genie\bin\cloudflared.exe'
if (-not (Test-Path $cloudflared)) {
    $cloudflaredCommand = Get-Command cloudflared.exe -ErrorAction SilentlyContinue
    if ($cloudflaredCommand) { $cloudflared = $cloudflaredCommand.Source }
}
if (-not (Test-Path $cloudflared)) { throw "cloudflared.exe not found at $cloudflared or on PATH. Install the free Cloudflare tunnel client first." }
$python = Join-Path $AppDir '.venv\Scripts\python.exe'
$cfLog = Join-Path $LogDir 'cloudflared.log'
$cfErr = Join-Path $LogDir 'cloudflared.err.log'
$uvLog = Join-Path $LogDir 'uvicorn.log'
$uvErr = Join-Path $LogDir 'uvicorn.err.log'

function Get-TunnelUrl {
    foreach ($file in @($cfLog, $cfErr)) {
        if (Test-Path $file) {
            $match = Select-String -Path $file -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' | Select-Object -Last 1
            if ($match) { return $match.Matches[0].Value }
        }
    }
    return $null
}

# Start the tunnel if it is not already running.
if (-not (Get-Process -Name cloudflared -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $cloudflared -ArgumentList @('tunnel', '--url', 'http://127.0.0.1:8000', '--no-autoupdate') `
        -WindowStyle Hidden -RedirectStandardOutput $cfLog -RedirectStandardError $cfErr | Out-Null
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 1
        if (Get-TunnelUrl) { break }
    }
}
$url = Get-TunnelUrl
if (-not $url) { throw 'Cloudflare tunnel URL not found in log' }

# Restart the API with the current tunnel origin allowed.
$listener = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($listener) { Stop-Process -Id $listener.OwningProcess -Force; Start-Sleep -Milliseconds 700 }

$env:PYTHONIOENCODING = 'utf-8'
$env:TWIGGY_LLM_ENABLED = '0'
$env:TWIGGY_DATA_DIR = $DatasetDir
$extraOrigins = ''
if ($env:TWIGGY_FRONTEND_ORIGINS) {
    $extraOrigins = ',' + $env:TWIGGY_FRONTEND_ORIGINS.Trim(',')
}
$env:TWIGGY_CORS_ORIGINS = "$url,http://localhost:5173,http://127.0.0.1:5173$extraOrigins"
$env:TWIGGY_MCP_ALLOWED_ORIGINS = "$url,http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000$extraOrigins"
Start-Process -FilePath $python -ArgumentList @('-m', 'uvicorn', 'main:app', '--host', '127.0.0.1', '--port', '8000') `
    -WorkingDirectory $AppDir -WindowStyle Hidden -RedirectStandardOutput $uvLog -RedirectStandardError $uvErr | Out-Null

Write-Output "Twiggy Genie live at $url"
