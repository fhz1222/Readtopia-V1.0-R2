$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
if (-not (Get-Command uv.exe -ErrorAction SilentlyContinue)) { throw 'Install uv and Python 3.12 before setup.' }
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw 'Install Node.js 22.13 or later before setup.' }
$node = [version]((& node.exe --version).TrimStart('v'))
if ($node -lt [version]'22.13') { throw 'Node.js 22.13 or later is required.' }
& uv.exe sync --locked --python 3.12
if ($LASTEXITCODE) { throw 'Python dependency installation failed.' }
Push-Location frontend
try {
  & npm.cmd ci --no-audit --no-fund
  if ($LASTEXITCODE) { throw 'Frontend dependency installation failed.' }
  & npm.cmd run build
  if ($LASTEXITCODE) { throw 'Frontend build failed.' }
} finally { Pop-Location }
