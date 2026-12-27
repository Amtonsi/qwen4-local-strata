from pathlib import Path
import hashlib
import shutil
import urllib.request
import zipfile

WORK = Path(__file__).resolve().parent
TARGET = WORK / "staging" / "4gbVramStrata-v0.2.0-windows-x64.zip"
PART = TARGET.with_suffix(".part")
OUT = WORK / "strata"
URL = "https://github.com/RandoTeam/4gbVramStrata/releases/download/v0.2.0/4gbVramStrata-v0.2.0-windows-x64.zip"
SIZE = 228949445
SHA256 = "b6d1ecb1efe8ca3681ee8d2225dd5468ff863539fb461a1021614e40d7a294cc"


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
            raise RuntimeError("Server did not honor resume range")
        with PART.open("ab") as stream:
            shutil.copyfileobj(response, stream, 16 * 1024 * 1024)
    if PART.stat().st_size != SIZE or digest(PART) != SHA256:
        raise RuntimeError("Strata size or SHA-256 mismatch")
    PART.replace(TARGET)

with zipfile.ZipFile(TARGET) as archive:
    if archive.testzip() is not None:
        raise RuntimeError("Strata ZIP CRC failure")
    for member in archive.infolist():
        destination = (OUT / member.filename).resolve()
        if not destination.is_relative_to(OUT.resolve()):
            raise RuntimeError(f"Unsafe ZIP member: {member.filename}")
    archive.extractall(OUT)
print("STRATA_OK", OUT, SIZE, SHA256)
