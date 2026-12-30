# PowerShell 7, Git, Rust MSVC x64 and Python x64. No downloads at recognition time.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Target,
    [string]$Python = "C:\Python314\python.exe",
    [string]$Cache = (Join-Path $env:TEMP "sputnik-components")
)
$ErrorActionPreference = "Stop"
$revision = "c2e03f26442ab2e4b9e14c3919a85eede2f86d84"
$hashes = @{
    "en-ru-uk.tzf" = "5215D4E6C90B9C119F1267862D83833BA5B6EA9C28C5DF4EBEFE4265E26F2F53"
    "silero_vad.onnx" = "4F4FD094F7D05A852D037C5C190C91FD2C0B87047F4F788DA63AD7322E7FBC13"
    "tinypar.tpar" = "E8B35212B43FD673DE7FD86CED813FE44A2B126132A52B1C394D227E04917F4C"
}
$Target = (Resolve-Path -LiteralPath $Target).Path
$destination = Join-Path $Target "voice\tinyasr"
$source = Join-Path $Cache ("tinyasr-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $source -Force | Out-Null
function Invoke-SpeechGit {
    & git -C $source -c core.autocrlf=false @args
    if ($LASTEXITCODE) {throw "TinyASR source checkout failed"}
}
Invoke-SpeechGit init --quiet
Invoke-SpeechGit remote add origin https://github.com/dkaraush/tinyasr.git
Invoke-SpeechGit config remote.origin.promisor true
Invoke-SpeechGit config remote.origin.partialclonefilter blob:none
Invoke-SpeechGit fetch --quiet --depth=1 --filter=blob:none origin $revision
$patterns = @("/src/", "/Cargo.toml", "/LICENSE", "/README.md", "/include/") + @($hashes.Keys | ForEach-Object {"/models/$_.gz"})
Invoke-SpeechGit sparse-checkout set --no-cone @patterns
Invoke-SpeechGit checkout --quiet --detach $revision
if ((Invoke-SpeechGit rev-parse HEAD) -ne $revision) {throw "Unexpected TinyASR version"}
$stage = Join-Path $source "bundle"
New-Item -ItemType Directory -Path $stage | Out-Null
foreach ($name in $hashes.Keys) {
    $inputFile = Join-Path $source "models\$name.gz"
    if ((Get-FileHash -LiteralPath $inputFile).Hash -ne $hashes[$name]) {throw "Hash mismatch for $name"}
    $compressed = [IO.File]::OpenRead($inputFile)
    try {
        $gz = [IO.Compression.GZipStream]::new($compressed, [IO.Compression.CompressionMode]::Decompress)
        try {
            $out = [IO.File]::Create((Join-Path $stage $name))
            try {$gz.CopyTo($out)} finally {$out.Dispose()}
        } finally {$gz.Dispose()}
    } finally {$compressed.Dispose()}
}
& cargo rustc --offline --manifest-path "$source\Cargo.toml" --target-dir "$source\target" --release --lib --features c-api --crate-type cdylib
if ($LASTEXITCODE) {throw "Building TinyASR failed"}
Copy-Item -LiteralPath "$source\target\release\tinyasr.dll","$source\LICENSE" -Destination $stage
& $Python -m pip install --target "$stage" --only-binary=:all: --no-deps av==19.1.0
if ($LASTEXITCODE) {throw "PyAV installation failed"}
& $Python -I -B -c "import ctypes, pathlib, sys; sys.path.insert(0,sys.argv[1]); import av; assert av.__version__=='19.1.0' and ctypes.CDLL(str(pathlib.Path(sys.argv[1])/'tinyasr.dll')).tinyasr_version()==10" $stage
if ($LASTEXITCODE) {throw "Speech runtime check failed"}
New-Item -ItemType Directory -Path $destination -Force | Out-Null
Get-ChildItem -LiteralPath $stage | Copy-Item -Destination $destination -Recurse -Force
Write-Output "TinyASR installed in $destination"
