$ErrorActionPreference = 'Stop'

# Resolve the named environment once. Running conda independently for each
# service can cause collisions between conda's Windows activation temp files.
$environmentName = if ($env:FLUGEL_CONDA_ENV) { $env:FLUGEL_CONDA_ENV } else { 'flugel' }
$candidates = @()
if ($env:CONDA_PREFIX) { $candidates += $env:CONDA_PREFIX }
$registry = Join-Path $HOME '.conda\environments.txt'
if (Test-Path -LiteralPath $registry) {
    $candidates += Get-Content -LiteralPath $registry
}
foreach ($base in @("$HOME\anaconda3", "$HOME\miniconda3", "$HOME\miniforge3", "$env:LOCALAPPDATA\anaconda3", "$env:LOCALAPPDATA\miniconda3")) {
    $candidates += Join-Path $base "envs\$environmentName"
}
$prefix = $null
foreach ($candidate in $candidates) {
    if ([string]::IsNullOrWhiteSpace($candidate)) { continue }
    $candidate = $candidate.Trim()
    if ((Split-Path -Leaf $candidate) -ieq $environmentName -and
        (Test-Path -LiteralPath (Join-Path $candidate 'python.exe'))) {
        $prefix = (Resolve-Path -LiteralPath $candidate).Path
        break
    }
}
if (-not $prefix) {
    Write-Error "Conda environment '$environmentName' was not found. Activate it or register it with Conda."
    exit 1
}

$python = Join-Path $prefix 'python.exe'
$env:CONDA_PREFIX = $prefix
$env:CONDA_DEFAULT_ENV = $environmentName
$env:PATH = (@($prefix, "$prefix\Library\mingw-w64\bin", "$prefix\Library\usr\bin", "$prefix\Library\bin", "$prefix\Scripts", "$prefix\bin") -join ';') + ';' + $env:PATH
$env:PYTHONPATH = if ($env:PYTHONPATH) { "$PSScriptRoot;$env:PYTHONPATH" } else { $PSScriptRoot }
$env:PYTHONUNBUFFERED = '1'
Write-Host "Using Python: $python"
& $python (Join-Path $PSScriptRoot 'launch.py')
exit $LASTEXITCODE
