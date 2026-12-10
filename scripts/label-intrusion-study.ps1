param([ValidateSet('A','B')][string]$Annotator = 'A', [int]$VideoIndex = 1)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$config = Join-Path $root 'mai-bench\studies\intrusion-all-1s-v1\config.yaml'
$python = Join-Path $root 'mai-bench\.label-venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run .\scripts\setup-bench-label.ps1 first.' }
$rows = @(Import-Csv -LiteralPath (Join-Path $root 'mai-bench\studies\intrusion-all-1s-v1\data\videos.csv'))
if ($VideoIndex -lt 1 -or $VideoIndex -gt $rows.Count) { throw "VideoIndex must be 1..$($rows.Count)" }
Push-Location -LiteralPath (Join-Path $root 'mai-bench')
try {
    & $python -m mai_bench label -c $config --video $rows[$VideoIndex - 1].video --annotator $Annotator
    if ($LASTEXITCODE -ne 0) { throw 'Annotation tool failed; inspect the preceding message.' }
} finally { Pop-Location }
