param([string]$Destination)
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
if (!$Destination) { $Destination=Join-Path $root 'dist' }
New-Item -ItemType Directory -Path $Destination -Force | Out-Null
$Destination=(Resolve-Path $Destination).Path
$zip=Join-Path $Destination 'qwen4-local-strata-win-x64.zip'
Push-Location $root
try {
    & "$PSScriptRoot\build-widget.ps1"
    # Only committed files and the compiled widget. No local configuration or history.
    git archive --format=zip "--output=$zip" HEAD
    if ($LASTEXITCODE) { throw 'git archive failed' }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive=[System.IO.Compression.ZipFile]::Open($zip,'Update')
    try {
        [void][System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
            $archive,(Join-Path $root 'scripts\StrataOrb.exe'),'scripts/StrataOrb.exe')
    } finally { $archive.Dispose() }
    Copy-Item -LiteralPath "$PSScriptRoot\install.ps1" -Destination $Destination -Force
    $lines=foreach ($name in 'qwen4-local-strata-win-x64.zip','install.ps1') {
        (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $Destination $name)).Hash.ToLowerInvariant()+'  '+$name
    }
    $lines | Set-Content -LiteralPath (Join-Path $Destination 'SHA256SUMS.txt') -Encoding ascii
    Write-Output $lines
} finally { Pop-Location }
