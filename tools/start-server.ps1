param([string]$Python='python')
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
$app=Join-Path $root 'qwen4-upgrade\strata\4gbVramStrata-v0.2.0-windows-x64'
$env:STRATA_BACKEND='shared'
$env:STRATA_CONFIG_HOME=Join-Path $root 'config'
$env:HF_HOME=Join-Path $root 'cache\huggingface'
Push-Location -LiteralPath $app
try {
    & $Python -X utf8 -u serve\magnitude_bridge.py --config (Join-Path $root 'config\strata-models.json') --port 18080
    if ($LASTEXITCODE) { throw "Server exited with $LASTEXITCODE" }
} finally { Pop-Location }
