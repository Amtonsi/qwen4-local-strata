from pathlib import Path
import hashlib
import shutil
import urllib.request
import zipfile

WORK = Path(__file__).resolve().parent
OUT = WORK / "staging" / "cuda-runtime"
OUT.mkdir(parents=True, exist_ok=True)
ITEMS = [
    (
        "https://github.com/ggml-org/llama.cpp/releases/download/b13468/llama-b13468-bin-win-cuda-12.4-x64.zip",
        "llama-b13468-bin-win-cuda-12.4-x64.zip",
        395365030,
        "69409c9bc524b81140e5ea00151855740554eb2f8a993b93cd18a0e5a3e105a9",
    ),
    (
        "https://github.com/ggml-org/llama.cpp/releases/download/b13468/cudart-llama-bin-win-cuda-12.4-x64.zip",
        "cudart-llama-bin-win-cuda-12.4-x64.zip",
        391443627,
        "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6",
    ),
]


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(16 * 1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


for url, name, size, expected_hash in ITEMS:
    target = WORK / "staging" / name
    partial = target.with_suffix(".part")
    if not target.is_file() or target.stat().st_size != size or digest(target) != expected_hash:
        offset = partial.stat().st_size if partial.exists() else 0
        request = urllib.request.Request(url, headers={"Range": f"bytes={offset}-"} if offset else {})
        with urllib.request.urlopen(request, timeout=180) as response:
            if offset and response.status != 206:
                raise RuntimeError("Server did not honor resume range")
            with partial.open("ab") as stream:
                shutil.copyfileobj(response, stream, 16 * 1024 * 1024)
        if partial.stat().st_size != size or digest(partial) != expected_hash:
            raise RuntimeError(f"Size or SHA-256 mismatch for {name}")
        partial.replace(target)
    with zipfile.ZipFile(target) as archive:
        if archive.testzip() is not None:
            raise RuntimeError(f"CRC failure: {name}")
        for member in archive.infolist():
            destination = (OUT / member.filename).resolve()
            if not destination.is_relative_to(OUT.resolve()):
                raise RuntimeError(f"Unsafe ZIP member: {member.filename}")
        archive.extractall(OUT)
    print("CUDA_ASSET_OK", name, size, expected_hash, flush=True)
print("CUDA_RUNTIME", OUT)
