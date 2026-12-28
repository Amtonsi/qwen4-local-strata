from pathlib import Path
import argparse
import json
import socket
import subprocess
import time
import urllib.request

import sys
HOME = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HOME/'qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64'))
from serve.paths import FREEFALL as PYTHON
CONFIG = HOME/"config/freefall.toml"
LOG = HOME/"FreefallData/brain.log"
RUNS = HOME/"FreefallData/runs"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def brain_running():
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", 8765)) == 0


def bridge_ready():
    try:
        with urllib.request.urlopen("http://127.0.0.1:18080/health", timeout=3) as response:
            return json.load(response).get("service") == "llama.cpp CUDA"
    except Exception:
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-wait", action="store_true")
    args = parser.parse_args()
    if brain_running():
        return
    if not args.no_wait:
        deadline = time.monotonic() + 1800
        while not bridge_ready():
            if time.monotonic() >= deadline:
                raise TimeoutError("Strata did not become ready within 30 minutes")
            time.sleep(2)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    RUNS.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as log:
        process = subprocess.Popen([
            str(PYTHON), "-I", "-B", "-m", "freefall.cli", "serve",
            "--config", str(CONFIG), "--host", "127.0.0.1", "--port", "8765",
            "--runs-dir", str(RUNS), "--only-named-hosted",
        ], cwd=str(HOME), stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        process.wait()


if __name__ == "__main__":
    main()
