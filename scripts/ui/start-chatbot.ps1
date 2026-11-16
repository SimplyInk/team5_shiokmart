# NOTE: tested on Windows PowerShell 5.1. The macOS version is not tested.
# Start the chatbot page on the port set in .env (Windows). No arguments.
# Usage: .\scripts\ui\start-chatbot.ps1   (run from the repo, or give the full path)
# Needs: conda on PATH, the "shiokmart" conda env, and a .env file in the repo root.
# Logs go to outputs\ui-chatbot.log and outputs\ui-chatbot.err.log.

$ErrorActionPreference = 'Stop'
$App = 'chatbot'
$Key = 'CHATBOT_UI_PORT'
$DefaultPort = 8501
$Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)

$Port = $DefaultPort
$EnvFile = Join-Path $Root '.env'
if (Test-Path $EnvFile) {
    $line = Get-Content $EnvFile | Where-Object { $_ -match "^\s*$Key\s*=" } | Select-Object -Last 1
    if ($line) { $Port = [int](($line -split '=', 2)[1]).Trim() }
}

$Listening = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
if ($Listening.Count -gt 0) {
    Write-Host "$App is already running on http://127.0.0.1:$Port"
    exit 0
}

$OutDir = Join-Path $Root 'outputs'
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$Log = Join-Path $OutDir "ui-$App.log"
$Err = Join-Path $OutDir "ui-$App.err.log"

Start-Process -FilePath 'cmd.exe' `
    -ArgumentList '/c', 'conda', 'run', '-n', 'shiokmart', 'python', 'scripts\run_ui.py', $App `
    -WorkingDirectory $Root -WindowStyle Hidden `
    -RedirectStandardOutput $Log -RedirectStandardError $Err | Out-Null

for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 1
    $Listening = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    if ($Listening.Count -gt 0) {
        Write-Host "$App started: http://127.0.0.1:$Port"
        Write-Host "logs: $Log"
        exit 0
    }
}
Write-Host "$App did not start within 60 seconds. Check $Err"
exit 1
