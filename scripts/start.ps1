param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$python = '.venv/Scripts/python.exe'
if (-not (Test-Path $python) -or -not (Test-Path 'frontend/dist/index.html')) {
  throw 'Run scripts/setup.ps1 before starting Readtopia.'
}
& $python -m backend.app.launch $(if ($NoBrowser) { '--no-browser' } else { '--browser' })
exit $LASTEXITCODE
