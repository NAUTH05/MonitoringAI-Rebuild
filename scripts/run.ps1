param([int]$Port = 8100)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) { throw 'Run .\scripts\setup.ps1 first' }
    if (-not (Test-Path -LiteralPath 'web\dist\index.html')) { throw 'Web is not built. Run .\scripts\setup.ps1 first' }
    & .\.venv\Scripts\python.exe -m ai_monitoring.cli --port $Port
} finally { Pop-Location }
