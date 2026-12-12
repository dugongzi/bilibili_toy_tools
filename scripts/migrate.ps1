param(
    [string]$DatabaseHost = '127.0.0.1'
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $projectRoot 'backend\.venv\Scripts\python.exe'
$configPath = Join-Path $projectRoot 'backend\alembic.ini'

if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw "Python interpreter missing: $pythonPath"
}

$previousDbHost = $env:DB_HOST
try {
    $env:DB_HOST = $DatabaseHost
    & $pythonPath -m alembic -c $configPath upgrade head
    $migrationExitCode = $LASTEXITCODE
}
finally {
    $env:DB_HOST = $previousDbHost
}

exit $migrationExitCode
