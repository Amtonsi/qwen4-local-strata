$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (!(Test-Path -LiteralPath $compiler)) { throw 'Install .NET Framework 4.8 with C# compiler.' }
$target=Join-Path $root 'scripts\StrataOrb.exe'
$source=Join-Path $root 'scripts\StrataOrb.cs'
& $compiler /nologo /target:winexe /optimize+ /platform:x64 /reference:System.Drawing.dll /reference:System.Windows.Forms.dll /reference:System.Net.Http.dll /reference:System.Web.Extensions.dll "/out:$target" $source
if ($LASTEXITCODE) { throw "Widget build failed ($LASTEXITCODE)" }
Write-Output $target
