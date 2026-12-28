# Windows PowerShell 5.1 or PowerShell 7. Per-user installation, no elevation.
param(
    [string]$InstallDir=(Join-Path $env:LOCALAPPDATA 'Qwen4LocalStrata'),
    [string]$Python='python',
    [switch]$Update,
    [switch]$SkipDependencies,
    [switch]$FetchRuntime,
    [switch]$StartAtLogin
)
$ErrorActionPreference='Stop'
$root=[IO.Path]::GetFullPath($InstallDir)
$marker=Join-Path $root 'config\installed.local.json'
if (Test-Path -LiteralPath (Join-Path $root '.git')) { throw 'Use git pull in a development checkout.' }
if ((Test-Path -LiteralPath $root) -and !(Test-Path -LiteralPath $marker) -and
    (Get-ChildItem -LiteralPath $root -Force | Select-Object -First 1)) {
    throw 'Choose an empty directory or a previous installation created with this script.'
}
$work=Join-Path ([IO.Path]::GetTempPath()) ('strata-install-'+[guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
$archiveName='qwen4-local-strata-win-x64.zip'
$zip=Join-Path $work $archiveName
$sum=Join-Path $work 'SHA256SUMS.txt'
if (!$Update -and (Test-Path -LiteralPath (Join-Path $PSScriptRoot $archiveName))) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $archiveName) -Destination $zip
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'SHA256SUMS.txt') -Destination $sum
} else {
    $release=Invoke-RestMethod -Uri 'https://api.github.com/repos/Amtonsi/qwen4-local-strata/releases/latest'
    $tag=$release.tag_name
    if ($tag -notmatch '^v[0-9]+\.[0-9]+\.[0-9]+$') { throw 'Invalid release tag' }
    $url="https://github.com/Amtonsi/qwen4-local-strata/releases/download/$tag"
    Invoke-WebRequest -UseBasicParsing -Uri "$url/SHA256SUMS.txt" -OutFile $sum
    Invoke-WebRequest -UseBasicParsing -Uri "$url/$archiveName" -OutFile $zip
}
$hash=(Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
if ((Get-Content -LiteralPath $sum) -notcontains ($hash+'  '+$archiveName)) { throw 'Archive SHA-256 mismatch' }
$stage=Join-Path $work 'files'
Expand-Archive -LiteralPath $zip -DestinationPath $stage
if (!(Test-Path -LiteralPath (Join-Path $stage 'scripts\StrataOrb.exe'))) { throw 'Incomplete release' }
$previous=@{}
if (Test-Path -LiteralPath $marker) {
    $info=Get-Content -LiteralPath $marker -Raw | ConvertFrom-Json
    foreach ($entry in $info.files) { $previous[$entry.path]=$entry.hash }
}
$manifest=@()
$plan=@()
foreach ($file in Get-ChildItem -LiteralPath $stage -Force -File -Recurse) {
    $relative=$file.FullName.Substring($stage.Length+1)
    $dest=Join-Path $root $relative
    $newHash=(Get-FileHash -LiteralPath $file.FullName).Hash
    $manifest+=@{path=$relative; hash=$newHash}
    if (Test-Path -LiteralPath $dest) {
        $oldHash=(Get-FileHash -LiteralPath $dest).Hash
        if ($oldHash -eq $newHash) { continue }
        if ($relative -like 'config\*') { $manifest[-1].hash=$previous[$relative];continue }
        if ($previous[$relative] -ne $oldHash) { throw "Local changes in $relative. Back up and resolve before updating." }
        $handle=[IO.File]::Open($dest,'Open','ReadWrite','None')
        $handle.Dispose()
    }
    $plan+=@{source=$file.FullName; target=$dest; path=$relative}
}
New-Item -ItemType Directory -Path $root -Force | Out-Null
$venv=Join-Path $root '.venv'
$py=Join-Path $venv 'Scripts\python.exe'
if (!$SkipDependencies) {
    if (!(Test-Path -LiteralPath $py)) {
        & $Python -m venv $venv
        if ($LASTEXITCODE) { throw 'Python environment creation failed' }
    }
    & $py -m pip install -r (Join-Path $stage 'requirements.txt')
    if ($LASTEXITCODE) { throw 'Dependency installation failed' }
}
$backup=Join-Path $work 'previous'
$written=@()
try {
    foreach ($item in $plan) {
        $dest=$item.target
        New-Item -ItemType Directory -Force -Path (Split-Path $dest -Parent) | Out-Null
        if (Test-Path -LiteralPath $dest) {
            $bak=Join-Path $backup $item.path
            New-Item -ItemType Directory -Force -Path (Split-Path $bak -Parent) | Out-Null
            Copy-Item -LiteralPath $dest -Destination $bak
        }
        $written+=@($item)
        Copy-Item -LiteralPath $item.source -Destination $dest -Force
    }
    $newMarker=$marker+'.tmp'
    @{archive=$hash; files=$manifest} | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $newMarker -Encoding utf8
    Move-Item -LiteralPath $newMarker -Destination $marker -Force
} catch {
    foreach ($item in $written) {
        $bak=Join-Path $backup $item.path
        if (Test-Path -LiteralPath $bak) { Copy-Item -LiteralPath $bak -Destination $item.target -Force }
        elseif (Test-Path -LiteralPath $item.target) { Remove-Item -LiteralPath $item.target -Force }
    }
    throw
}
if ($FetchRuntime) {
    if (!(Test-Path -LiteralPath $py)) { throw 'Run without -SkipDependencies to install the runtime.' }
    & $py (Join-Path $root 'qwen4-upgrade\fetch_cuda.py')
    if ($LASTEXITCODE) { throw 'Runtime download failed. Retry with -FetchRuntime.' }
}
if ($StartAtLogin) {
    $folder=[Environment]::GetFolderPath('Startup')
    $shell=New-Object -ComObject WScript.Shell
    foreach ($name in 'Server','Widget') {
        $link=$shell.CreateShortcut((Join-Path $folder "Qwen4LocalStrata-$name.lnk"))
        $link.WorkingDirectory=$root
        if ($name -eq 'Widget') { $link.TargetPath=Join-Path $root 'scripts\StrataOrb.exe' }
        else { $link.TargetPath=Join-Path $env:WINDIR 'System32\wscript.exe'; $link.Arguments='"'+(Join-Path $root 'scripts\start_strata.vbs')+'"' }
        $link.Save()
    }
}
Write-Output "Installed in $root. Changed files: $($plan.Count). Setup: docs\SETUP.md."
if (Test-Path -LiteralPath $backup) { Write-Output "Previous files: $backup" }
# Clean only this invocation's unpacked release in the temporary directory.
$tempPrefix=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')+'\strata-install-'
if ($work.StartsWith($tempPrefix,[StringComparison]::OrdinalIgnoreCase) -and
    ((Split-Path $work -Leaf) -match '^strata-install-[0-9a-f]{32}$')) {
    foreach ($artifact in $stage,$zip,$sum) {
        $full=[IO.Path]::GetFullPath($artifact)
        if ($full.StartsWith($work+'\',[StringComparison]::OrdinalIgnoreCase)) {
            Remove-Item -LiteralPath $full -Recurse -Force
        }
    }
    if (!(Test-Path -LiteralPath $backup)) { Remove-Item -LiteralPath $work }
}
