# Windows only. No live HTTP, startup hooks, chat storage or model files.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
# Reuse the same ignored directory next to pets/ instead of copying fonts and sprites on every run.
$work = Join-Path $root '.cache'
New-Item -ItemType Directory -Path $work -Force | Out-Null
if ((Get-Item -LiteralPath $work -Force).LinkType) { throw 'Expected a local build directory' }
$preview = Join-Path $work 'widget-memory'
New-Item -ItemType Directory -Path $preview -Force | Out-Null
$compiler = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$exe = "$work\check-widget-memory.exe"
& $compiler /nologo /target:exe /main:WidgetTests /platform:x64 /reference:System.Drawing.dll /reference:System.Windows.Forms.dll /reference:System.Net.Http.dll /reference:System.Web.Extensions.dll "/out:$exe" "$root\scripts\StrataOrb.cs" "$PSScriptRoot\check-widget-memory.cs"
if ($LASTEXITCODE) { throw 'Widget test build failed' }
& $exe $preview
if ($LASTEXITCODE) { throw 'Widget tests failed' }
Write-Output "Previews: $preview"
