$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$pointer = Join-Path $root 'var\operations-study-latest.txt'
if (-not (Test-Path -LiteralPath $pointer)) { Write-Output 'No operational study has been started.'; exit 0 }
$campaign = (Get-Content -LiteralPath $pointer -Raw).Trim()
$resolved = [IO.Path]::GetFullPath($campaign)
$allowed = [IO.Path]::GetFullPath((Join-Path $root 'mai-bench\runs')) + [IO.Path]::DirectorySeparatorChar
if (-not $resolved.StartsWith($allowed, [StringComparison]::OrdinalIgnoreCase)) { throw 'Study path is outside the project runs directory.' }
Set-Content -LiteralPath (Join-Path $resolved 'STOP') -Value 'Requested graceful stop' -Encoding ascii
Write-Output 'Stop requested. The runner will close its own server and preserve collected evidence.'
