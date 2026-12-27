from pathlib import Path
import hashlib
import json
import shutil
import urllib.request
import zipfile

WORK = Path(__file__).resolve().parent
OUT = WORK / "staging"
OUT.mkdir(parents=True, exist_ok=True)
APP = WORK.parent / "QwenLocal"
ITEMS = [
    (
        "https://github.com/ggml-org/llama.cpp/releases/download/b13468/llama-b13468-bin-win-vulkan-x64.zip",
        OUT / "llama-b13468-bin-win-vulkan-x64.zip",
        31011573,
        None,
    ),
    (
        "https://huggingface.co/OpenUncensored/Qwen4-35B-A3B-Uncensored-GGUF/resolve/main/mtp-Qwen4-35B-A3B-Uncensored-Q4_K_M.gguf",
        OUT / "mtp-Qwen4-35B-A3B-Uncensored-Q4_K_M.gguf",
        1288913056,
        "81a51bab19ea053589b42350408b6b0d8248fb49ee410c2f8d028791db90a780",
    ),
]


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(16 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def valid(path, size, expected_hash):
    return path.is_file() and path.stat().st_size == size and (
        expected_hash is None or sha256(path) == expected_hash
    )


report = {"assets": []}
for url, target, expected_size, expected_hash in ITEMS:
    if not valid(target, expected_size, expected_hash):
        partial = target.with_suffix(target.suffix + ".part")
        offset = partial.stat().st_size if partial.exists() else 0
        if offset > expected_size:
            raise RuntimeError(f"Oversized partial download: {partial}")
        if offset < expected_size:
            request = urllib.request.Request(
                url, headers={"Range": f"bytes={offset}-"} if offset else {}
            )
            with urllib.request.urlopen(request, timeout=180) as response:
                if offset and response.status != 206:
                    raise RuntimeError("Server did not honor the resume range")
                with partial.open("ab") as stream:
                    shutil.copyfileobj(response, stream, 16 * 1024 * 1024)
        if partial.stat().st_size != expected_size:
            raise RuntimeError(
                f"Incomplete download: {partial} {partial.stat().st_size} != {expected_size}"
            )
        if expected_hash and sha256(partial) != expected_hash:
            raise RuntimeError(f"SHA-256 mismatch for {partial}")
        partial.replace(target)
    digest = sha256(target)
    if expected_hash and digest != expected_hash:
        raise RuntimeError(f"SHA-256 mismatch for {target}")
    report["assets"].append(
        {"path": str(target), "size": expected_size, "sha256": digest, "url": url}
    )
    print(target.name, expected_size, digest, flush=True)

archive_path = OUT / "llama-b13468-bin-win-vulkan-x64.zip"
runtime = OUT / "runtime"
with zipfile.ZipFile(archive_path) as archive:
    if archive.testzip() is not None:
        raise RuntimeError("Runtime ZIP CRC check failed")
    for member in archive.infolist():
        destination = (runtime / member.filename).resolve()
        if not destination.is_relative_to(runtime.resolve()):
            raise RuntimeError(f"Unsafe ZIP member: {member.filename}")
    archive.extractall(runtime)

mtp_source = OUT / "mtp-Qwen4-35B-A3B-Uncensored-Q4_K_M.gguf"
mtp_target = APP / "models" / "Qwen4-OpenUncensored" / mtp_source.name
if not valid(mtp_target, 1288913056, ITEMS[1][3]):
    shutil.copy2(mtp_source, mtp_target)
if not valid(mtp_target, 1288913056, ITEMS[1][3]):
    raise RuntimeError("Installed MTP verification failed")

report["runtime"] = str(runtime)
report["installed_mtp"] = str(mtp_target)
(WORK / "assets-report.json").write_text(
    json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
)
print("ASSETS_OK", runtime, mtp_target, flush=True)
