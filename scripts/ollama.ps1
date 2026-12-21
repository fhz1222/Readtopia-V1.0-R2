param([switch]$Pull)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$binary = if (Test-Path '.local/ollama.exe') { (Resolve-Path '.local/ollama.exe').Path } else { (Get-Command ollama.exe).Source }
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
if (-not $env:OLLAMA_MODELS) { $env:OLLAMA_MODELS = Join-Path (Get-Location).Path '.local/models' }
if ($Pull) { & $binary pull 'qwen3.5:4b-q4_K_M' } else { & $binary serve }
exit $LASTEXITCODE
