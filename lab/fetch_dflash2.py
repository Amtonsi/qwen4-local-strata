from pathlib import Path
import hashlib
import shutil
import urllib.request

WORK = Path(__file__).resolve().parent
TARGET = WORK / "staging" / "Qwen4-35B-A3B-Dflash2-Q8_0.gguf"
PART = TARGET.with_suffix(".part")
URL = "https://huggingface.co/dealignai/Qwen4-35B-A3B-UNCENSORED-GGUF/resolve/main/dflash2/Qwen4-35B-A3B-Dflash2-Q8_0.gguf"
SIZE = 431124672
SHA256 = "485982f25cb5664ae57eb875ca6a3150d1ba3639e276611e01ce805cf67875ca"


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(16 * 1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


if not TARGET.is_file() or TARGET.stat().st_size != SIZE or digest(TARGET) != SHA256:
    offset = PART.stat().st_size if PART.exists() else 0
    request = urllib.request.Request(URL, headers={"Range": f"bytes={offset}-"} if offset else {})
    with urllib.request.urlopen(request, timeout=180) as response:
        if offset and response.status != 206:
            raise RuntimeError("Server did not honor the resume range")
        with PART.open("ab") as stream:
            shutil.copyfileobj(response, stream, 16 * 1024 * 1024)
    if PART.stat().st_size != SIZE or digest(PART) != SHA256:
        raise RuntimeError("DFlash2 size or SHA-256 mismatch")
    PART.replace(TARGET)

installed = Path(__file__).resolve().parents[1] / "QwenLocal" / "models" / "Qwen4-OpenUncensored" / TARGET.name
if not installed.is_file() or installed.stat().st_size != SIZE or digest(installed) != SHA256:
    shutil.copy2(TARGET, installed)
assert installed.stat().st_size == SIZE and digest(installed) == SHA256
print("DFLASH2_OK", installed, SIZE, SHA256)
