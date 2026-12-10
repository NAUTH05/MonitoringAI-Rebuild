$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    & .\.venv\Scripts\python.exe -m pip install -r mai-bench\requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Cannot install benchmark dependencies' }
    if (-not (Test-Path -LiteralPath 'mai-bench\config.yaml')) {
        Copy-Item -LiteralPath 'mai-bench\config.example.yaml' -Destination 'mai-bench\config.yaml'
    }
} finally { Pop-Location }
