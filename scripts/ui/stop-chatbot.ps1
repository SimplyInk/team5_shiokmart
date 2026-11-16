# NOTE: tested on Windows PowerShell 5.1. The macOS version is not tested.
# Stop the chatbot page (Windows). No arguments.
# Usage: .\scripts\ui\stop-chatbot.ps1   (run from the repo, or give the full path)
# Stops whatever listens on the page's port (from .env) and its child processes.
# It does not touch the MySQL container.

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

$Pids = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique)
if ($Pids.Count -eq 0) {
    Write-Host "$App is not running on port $Port."
    exit 0
}
foreach ($ProcId in $Pids) {
    taskkill /PID $ProcId /T /F | Out-Null
    Write-Host "stopped $App (process $ProcId, port $Port)"
}
