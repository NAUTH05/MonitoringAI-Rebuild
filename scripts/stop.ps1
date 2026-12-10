param([int]$Port = 8100)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) { throw 'Project Python was not found. Run scripts/setup.ps1 first.' }
    & .\.venv\Scripts\python.exe -m ai_monitoring.control --port $Port
    if ($LASTEXITCODE) { throw 'Could not stop the project server; see the message above.' }
} finally { Pop-Location }
