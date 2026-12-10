$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    & .\.venv\Scripts\python.exe -m venv mai-bench\.label-venv
    if ($LASTEXITCODE -ne 0) { throw 'Cannot create annotation environment' }
    & .\mai-bench\.label-venv\Scripts\python.exe -m pip install 'opencv-python>=4.10,<5' 'pandas>=2.2,<4' 'PyYAML>=6,<7' 'scikit-learn>=1.5,<2'
    if ($LASTEXITCODE -ne 0) { throw 'Cannot install annotation environment' }
} finally { Pop-Location }
