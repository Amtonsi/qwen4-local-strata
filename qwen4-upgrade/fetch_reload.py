"""Install the optional, pinned CUDA server beside the original Strata engine."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
import urllib.request
import zipfile

STAGING = Path(__file__).resolve().parent / "staging"
ARCHIVE = "llama-b13909-bin-win-cuda-12.4-x64.zip"
URL = "https://github.com/ggml-org/llama.cpp/releases/download/b13909/" + ARCHIVE
SIZE = 394756351
SHA256 = "811e657b81b64776241a5dede8003955902793232ac8cddb4ee88891a6ab7de5"
# Same NVIDIA runtime package as the b13468 base install. Check each local
# dependency before sharing it with the optional engine.
CUDA = {
    "cublas64_12.dll": "e40202fe4223c1cd2d2dce7beec59e1ed61c7801bd827309183be9b50e358f4c",
    "cublasLt64_12.dll": "2a896460bef60ed57ef32b0875812f355a6984e671d638bb632f5e8c1d7a831f",
    "cudart64_12.dll": "d28e42265da7462162a54da6b7a99ea4fa2caf8139d862bb500db875d0b32dfc",
}
SERVER = {"ggml-base.dll", "ggml-cuda.dll", "ggml.dll", "libomp.dll", "llama-common.dll",
          "llama-server-impl.dll", "llama-server.exe", "llama.dll", "mtmd.dll"}


def matches(path, expected):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == expected


def install(staging, archive=None):
    base = staging / "cuda-runtime"
    out = staging / "cuda-reload-b13909"
    if out.exists():
        raise FileExistsError(f"Каталог уже существует, оставлен без изменений: {out}")
    if not (base / "llama-server.exe").is_file():
        raise FileNotFoundError("Сначала установите основной движок через fetch_cuda.py.")
    for name, expected in CUDA.items():
        if not matches(base / name, expected):
            raise ValueError(f"Не совпадает SHA-256 библиотеки {name}")
    with tempfile.TemporaryDirectory(dir=staging) as folder:
        tmp = Path(folder)
        if archive is None:
            archive = tmp / ARCHIVE
            with urllib.request.urlopen(URL, timeout=180) as response, archive.open("xb") as f:
                shutil.copyfileobj(response, f, length=1024**2)
        if archive.stat().st_size != SIZE or not matches(archive, SHA256):
            raise ValueError("Неверный размер или SHA-256 архива b13909.")
        build = tmp / "runtime"
        build.mkdir()
        with zipfile.ZipFile(archive) as source:
            names = set(source.namelist())
            cpu = {n for n in names if n.startswith("ggml-cpu-") and n.endswith(".dll")
                   and Path(n).name == n}
            if not cpu or not SERVER <= names:
                raise ValueError("Не все файлы сервера есть в архиве.")
            for name in SERVER | cpu:
                with source.open(name) as stream, (build / name).open("xb") as f:
                    shutil.copyfileobj(stream, f, length=1024**2)
        for name in CUDA:
            try:
                os.link(base / name, build / name)
            except OSError:
                shutil.copyfile(base / name, build / name)
        build.rename(out)
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Local copy of " + ARCHIVE)
    print(install(STAGING, parser.parse_args().archive))
