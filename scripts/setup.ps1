param([switch]$Gpu, [switch]$Gateway)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
        python -m venv .venv
        if ($LASTEXITCODE) { throw 'Could not create Python environment' }
    }
    $dependencyLock = if ($Gpu) { 'requirements-gpu.lock' } else { 'requirements.lock' }
    & .\.venv\Scripts\python.exe -m pip install -r $dependencyLock
    if ($LASTEXITCODE) { throw 'Could not install locked Python dependencies' }
    & .\.venv\Scripts\python.exe -m pip install --no-deps -e .
    if ($LASTEXITCODE) { throw 'Could not install project package' }
    if ($Gateway) {
        & .\.venv\Scripts\python.exe -m ai_monitoring.gateway_release
        if ($LASTEXITCODE) { throw 'go2rtc verification or installation failed' }
    }
    Push-Location web
    try {
        npm.cmd ci --no-fund --no-audit
        if ($LASTEXITCODE) { throw 'Could not install web dependencies' }
        npm.cmd run build
        if ($LASTEXITCODE) { throw 'Could not build web' }
    } finally { Pop-Location }
    Write-Host 'Ready. Run .\scripts\run.ps1 and open http://127.0.0.1:8100'
} finally { Pop-Location }
