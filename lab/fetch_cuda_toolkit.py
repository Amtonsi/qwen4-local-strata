from pathlib import Path
import hashlib
import shutil
import urllib.request

WORK = Path(__file__).resolve().parent
TARGET = WORK / "staging" / "cuda_12.9.1_576.57_windows.exe"
PART = TARGET.with_suffix(".part")
URL = "https://developer.download.nvidia.com/compute/cuda/12.9.1/local_installers/cuda_12.9.1_576.57_windows.exe"
SIZE = 3320000000


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(32 * 1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


if not TARGET.is_file() or TARGET.stat().st_size < 3000000000:
    offset = PART.stat().st_size if PART.exists() else 0
    request = urllib.request.Request(URL, headers={"Range": f"bytes={offset}-"} if offset else {})
    with urllib.request.urlopen(request, timeout=300) as response:
        if offset and response.status != 206:
            raise RuntimeError("Server did not honor resume range")
        with PART.open("ab") as stream:
            shutil.copyfileobj(response, stream, 32 * 1024 * 1024)
    PART.replace(TARGET)
print("CUDA_TOOLKIT_DOWNLOAD", TARGET.stat().st_size, digest(TARGET))
