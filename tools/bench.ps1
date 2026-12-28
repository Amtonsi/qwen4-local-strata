param([string]$Python='python', [ValidateSet('qwen4-standard','qwen4-heretic')][string]$Model='qwen4-heretic',
      [ValidateRange(1,100)][int]$Repeat=1,[string]$OutputFile='benchmark.local.json')
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
$oldPath=$env:PYTHONPATH
try {
    $env:PYTHONPATH=Join-Path $root 'qwen4-upgrade\strata\4gbVramStrata-v0.2.0-windows-x64'
    $test=Join-Path $root 'lab\verification-1227\freefall-tuning\context\cold\compute\actual.py'
    & $Python -B -X utf8 $test $Model mayak ok box math gen --repeat $Repeat --output $OutputFile
    if ($LASTEXITCODE) { throw "Benchmark failed ($LASTEXITCODE)" }
} finally { $env:PYTHONPATH=$oldPath }
