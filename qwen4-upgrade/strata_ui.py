import ctypes
import json
import msvcrt
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request


WORK = Path(__file__).resolve().parent
ROOT = WORK / "strata" / "4gbVramStrata-v0.2.0-windows-x64"
CONFIG = Path("F:/LocalAI/config/strata-models.json")
URL = "http://127.0.0.1:18080"
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
START_TIMEOUT = 600


SERVER_PYTHON = Path("C:/Python314/python.exe")


def server_command():
    return [str(SERVER_PYTHON), str(ROOT / "serve" / "magnitude_bridge.py"),
            "--config", str(CONFIG), "--port", "18080"]


def browser_command(executable):
    return [
        str(executable),
        "--user-data-dir=F:\\LocalAI\\strata-ui-profile",
        "--no-first-run",
        "--no-default-browser-check",
        "--app=" + URL,
    ]


def find_browser():
    candidates = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ]
    return next((path for path in candidates if path.is_file()), None)


def ready():
    try:
        with HTTP.open(URL + "/v1/models", timeout=2) as response:
            data = json.load(response)
        return isinstance(data, dict) and isinstance(data.get("data"), list)
    except (urllib.error.URLError, TimeoutError, ValueError):
        return False


def server_environment():
    env = os.environ.copy()
    env["STRATA_CONFIG_HOME"] = r"F:\LocalAI\config"
    env["HF_HOME"] = r"F:\LocalAI\cache\huggingface"
    env["STRATA_BACKEND"] = "shared"
    cuda_bin = r"F:\LocalAI\qwen4-upgrade\cuda-toolkit-flat\bin"
    env["PATH"] = cuda_bin + os.pathsep + env.get("PATH", "")
    return env


def start_server():
    env = server_environment()
    with (WORK / "strata-ui-server.log").open("w", encoding="utf-8") as log:
        return subprocess.Popen(
            server_command(),
            cwd=ROOT,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=NO_WINDOW | NEW_GROUP,
        )


def wait_ready(process):
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        if ready():
            return
        if process is not None and process.poll() is not None:
            raise RuntimeError("Strata завершила запуск. Подробности: " + str(WORK / "strata-ui-server.log"))
        time.sleep(0.5)
    raise TimeoutError("Истекло время запуска Strata.")


def run():
    with (WORK / "strata-ui.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return
        # The tray and QwenLocal keep using this service after the window closes.
        owned = None if ready() else start_server()
        wait_ready(owned)
        browser = find_browser()
        if browser is None:
            raise FileNotFoundError("Не найден Chrome или Edge для графического окна Strata.")
        subprocess.Popen(browser_command(browser), creationflags=NO_WINDOW).wait()


if __name__ == "__main__":
    try:
        run()
    except Exception as error:
        ctypes.windll.user32.MessageBoxW(None, str(error), "Qwen 4 — Strata", 0x10)
