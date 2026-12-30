# Run in PowerShell 7 on Windows x64. Target is the directory with the compiled EXE.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Target,
    [string]$Python = "C:\Python314\python.exe",
    [string]$Cache = (Join-Path $env:TEMP "sputnik-components")
)
$ErrorActionPreference = "Stop"
$Target = (Resolve-Path -LiteralPath $Target).Path
if (!(Test-Path -LiteralPath "$Target\desktop-pet-launcher.exe")) { throw "Launcher EXE missing" }
$voice = Join-Path $Target "voice"
New-Item -ItemType Directory -Path $Cache,$voice -Force | Out-Null
function Get-SputnikArchive([string]$Address,[string]$FileName,[string]$ExpectedHash) {
    $archive = Join-Path $Cache $FileName
    if (!(Test-Path -LiteralPath $archive)) {
        Invoke-WebRequest -Uri $Address -OutFile $archive
    }
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $ExpectedHash) {
        throw "Unexpected SHA-256 for $FileName. Check the cached archive."
    }
    return $archive
}
$wheel = Get-SputnikArchive "https://files.pythonhosted.org/packages/c0/4c/deb0861f7da9696f8a255f1731bb73e9412cca29c4b3888a3fcb2a930a59/vosk-0.3.45-py3-none-win_amd64.whl" "vosk-wheel.zip" "6994ddc68556c7e5730c3b6f6bad13320e3519b13ce3ed2aa25a86724e7c10ac"
$ru = Get-SputnikArchive "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip" "vosk-model-small-ru-0.22.zip" "961d5ff98a17f4aa6de69864d0aa71fa5bac682301d2b5d17a3f24c5c99a46d4"
$unpack = Join-Path $Cache ([Guid]::NewGuid().ToString())
Expand-Archive -LiteralPath $wheel -DestinationPath $unpack
Get-ChildItem -LiteralPath "$unpack\vosk" -Filter "*.dll" | Copy-Item -Destination $voice -Force
Expand-Archive -LiteralPath $ru -DestinationPath $voice -Force
& $Python -m pip install --only-binary=:all: pywin32==312 pywinauto==0.6.9
if ($LASTEXITCODE) {throw "Windows automation dependency installation failed"}
& $Python -m pip install --only-binary=:all: --upgrade --target "$Target\connectors" google-auth-oauthlib==1.6.0
if ($LASTEXITCODE) {throw "Google connector installation failed"}
& $Python -m pip install --only-binary=:all: --upgrade --target "$Target\web-engine" playwright==1.66.1
if ($LASTEXITCODE) {throw "Edge reader installation failed"}
$deskPackages = @("lxml==6.2.1", "Pillow==12.3.0", "winrt-runtime==4.2.1")
foreach ($component in "Media.Ocr","Graphics.Imaging","Storage.Streams","Globalization","Foundation","Foundation.Collections") {
    $deskPackages += "winrt-Windows.$component==4!10.0.28000.3231"
}
& $Python -m pip install --only-binary=:all: --upgrade --target "$Target\desk-engine" @deskPackages
if ($LASTEXITCODE) {throw "Window reader and Office installation failed"}
& "$PSScriptRoot\install-tinyasr.ps1" -Target $Target -Python $Python -Cache $Cache
Write-Output "Use SPUTNIK_PYTHON to select a different absolute Python path at run time."
