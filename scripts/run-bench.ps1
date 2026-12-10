param([int]$Port = 8100, [string]$Config = 'mai-bench\config.yaml')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
$monitorProcess = $null
$previousEnabled = $env:MAI_BENCH_ENABLED
$previousLogs = $env:MAI_BENCH_LOG_DIR
$previousManifest = $env:MAI_BENCH_MANIFEST
try {
    if ($Port -lt 1 -or $Port -gt 65535) { throw 'Port must be between 1 and 65535.' }
    $probe = New-Object System.Net.Sockets.TcpClient
    $portBusy = $false
    try {
        $pending = $probe.BeginConnect('127.0.0.1', $Port, $null, $null)
        if ($pending.AsyncWaitHandle.WaitOne(750)) {
            try { $probe.EndConnect($pending); $portBusy = $true } catch [System.Net.Sockets.SocketException] { }
        }
    } finally { $probe.Close() }
    if ($portBusy) {
        throw "Port $Port is already in use. Benchmark telemetry must be enabled when the server starts. Stop this project's server with .\scripts\stop.ps1 -Port $Port, then run .\scripts\run-bench.ps1 -Port $Port again. No process was stopped or started."
    }
    $configPath = (Resolve-Path -LiteralPath $Config).Path
    $python = Join-Path $projectRoot '.venv\Scripts\python.exe'
    Push-Location -LiteralPath 'mai-bench'
    try {
        & $python -m pytest tests -q
        if ($LASTEXITCODE -ne 0) { throw 'Benchmark compatibility tests failed' }
        & $python -m mai_bench check -c $configPath
        if ($LASTEXITCODE -ne 0) { throw 'Benchmark preflight failed; see mai-bench\README.md' }
        $launchJson = & $python -m mai_bench launch-info -c $configPath
        if ($LASTEXITCODE -ne 0) { throw 'Cannot create benchmark manifest' }
        $launch = $launchJson | ConvertFrom-Json
        $env:MAI_BENCH_ENABLED = 'true'
        $env:MAI_BENCH_LOG_DIR = $launch.log_dir
        $env:MAI_BENCH_MANIFEST = $launch.manifest
        $monitorProcess = Start-Process -FilePath $python -ArgumentList @('-m','mai_bench','monitor','-c',('"' + $configPath + '"'),'--tag',$launch.tag) -WindowStyle Hidden -PassThru -RedirectStandardOutput $launch.monitor_stdout -RedirectStandardError $launch.monitor_stderr
    } finally { Pop-Location }
    & $python -m ai_monitoring.cli --port $Port
    if ($LASTEXITCODE -ne 0) { throw 'AI_Monitoring exited with an error' }
} finally {
    if ($monitorProcess -and -not $monitorProcess.HasExited) { Stop-Process -Id $monitorProcess.Id -ErrorAction SilentlyContinue }
    $env:MAI_BENCH_ENABLED = $previousEnabled
    $env:MAI_BENCH_LOG_DIR = $previousLogs
    $env:MAI_BENCH_MANIFEST = $previousManifest
    Pop-Location
}
