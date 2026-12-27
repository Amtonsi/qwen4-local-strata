"""Own a loopback llama.cpp process for the native DeepSeek Harness Desktop.

desktop-path.txt must name the main installed desktop executable, whose lifetime
matches the application window. A short-lived updater/bootstrapper is unsuitable.
An existing native instance must implement activation when its EXE is run again.
Run with python.exe launch.pyw --model-only for API checks; Ctrl+C stops the model.
A subsequent ordinary launch requests the owner to open/activate the desktop.
"""

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request


ROOT = Path(__file__).resolve().parent
QWEN = ROOT.parent / "QwenLocal"
MODEL = QWEN / "models" / "Huihui-Qwen3.8-27B-abliterated.Q3_K_M.gguf"
SERVER = QWEN / "runtime" / "llama-server.exe"
ALIAS = "Huihui-Qwen3.8-27B-abliterated"
BASE = "http://127.0.0.1:18481"
KEY_FILE = ROOT / "model-key.txt"
MODEL_LOG = ROOT / "model.log"
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
LOG = logging.getLogger("QwenHarness")
WAIT_TIMEOUT = 258
WAIT_OBJECT_0 = 0
WAIT_ABANDONED = 128
CREATE_NO_WINDOW = 0x08000000
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000


class BasicLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong),
        ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class IOCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
    )]


class ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", BasicLimits),
        ("IoInfo", IOCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def windows_api():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    declarations = {
        "CreateMutexW": ([wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE),
        "CreateEventW": ([wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR], wintypes.HANDLE),
        "WaitForSingleObject": ([wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
        "SetEvent": ([wintypes.HANDLE], wintypes.BOOL),
        "ReleaseMutex": ([wintypes.HANDLE], wintypes.BOOL),
        "CloseHandle": ([wintypes.HANDLE], wintypes.BOOL),
        "CreateJobObjectW": ([wintypes.LPVOID, wintypes.LPCWSTR], wintypes.HANDLE),
        "SetInformationJobObject": ([wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD], wintypes.BOOL),
        "AssignProcessToJobObject": ([wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
        "OpenProcess": ([wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
    }
    for name, (arguments, result) in declarations.items():
        function = getattr(kernel, name)
        function.argtypes, function.restype = arguments, result
    return kernel


def require(result):
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return result


def token():
    if not KEY_FILE.exists():
        temporary = ROOT / (".model-key-" + secrets.token_hex(8) + ".tmp")
        try:
            with temporary.open("x", encoding="ascii", newline="\n") as file:
                file.write(secrets.token_urlsafe(48) + "\n")
                file.flush()
                os.fsync(file.fileno())
            try:
                # Windows rename is atomic on this volume and refuses to replace an existing file.
                temporary.rename(KEY_FILE)
            except FileExistsError:
                pass
        finally:
            temporary.unlink(missing_ok=True)
    value = KEY_FILE.read_text(encoding="utf-8-sig").strip()
    if not 16 <= len(value) <= 512 or any(not 33 <= ord(c) <= 126 for c in value):
        raise ValueError("Некорректный локальный ключ в model-key.txt.")
    return value


def desktop_path():
    path = Path((ROOT / "desktop-path.txt").read_text(encoding="utf-8-sig").strip())
    if not path.is_absolute() or not path.is_file() or path.suffix.lower() != ".exe":
        raise FileNotFoundError("desktop-path.txt должен содержать полный путь основного EXE DeepSeek Harness Desktop.")
    return path


def assert_qwenlocal_idle():
    try:
        with HTTP.open("http://127.0.0.1:18380/api/status", timeout=3) as response:
            status = json.load(response)
    except urllib.error.URLError as error:
        reason = error.reason
        if isinstance(reason, ConnectionRefusedError) or getattr(reason, "winerror", None) == 10061:
            return
        raise RuntimeError("Не удалось проверить занятость QwenLocal на порту 18380.") from error
    except (TimeoutError, OSError, ValueError) as error:
        raise RuntimeError("Не удалось проверить занятость QwenLocal на порту 18380.") from error
    if not isinstance(status, dict) or status.get("app") != "qwen-local-desk":
        raise RuntimeError("На порту 18380 обнаружен неизвестный сервис.")
    if status.get("busy") or status.get("model_state") != "unloaded":
        raise RuntimeError(
            "QwenLocal использует модель. Дождитесь завершения ответа, нажмите "
            "«Освободить память» в карточке модели QwenLocal и снова откройте Harness."
        )


def model_args(options):
    return [
        str(SERVER), "-m", str(MODEL), "--alias", ALIAS,
        "--host", "127.0.0.1", "--port", "18481",
        "--api-key-file", str(KEY_FILE),
        "--device", "Vulkan1", "--fit", "on", "--fit-target", str(options.fit_reserve),
        "--ctx-size", "16384", "--parallel", "1",
        "--threads", "4", "--threads-batch", "5",
        "--poll", "0", "--poll-batch", "0",
        "--batch-size", "256", "--ubatch-size", "128",
        "--cache-ram", "128", "--jinja", "--reasoning", "off",
        "--sleep-idle-seconds", "120", "--offline", "--no-ui",
    ]


def assign_model_job(kernel, job, process):
    handle = require(kernel.OpenProcess(0x0100 | 0x0001, False, process.pid))
    try:
        require(kernel.AssignProcessToJobObject(job, handle))
    finally:
        kernel.CloseHandle(handle)


def wait_for_model(process, local_token):
    deadline = time.monotonic() + 300
    next_guard = time.monotonic() + 5
    request = urllib.request.Request(BASE + "/v1/models", headers={"Authorization": "Bearer " + local_token})
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Сервер модели завершился с кодом {process.returncode}. См. {MODEL_LOG}")
        if time.monotonic() >= next_guard:
            assert_qwenlocal_idle()
            next_guard = time.monotonic() + 5
        try:
            with HTTP.open(request, timeout=2) as response:
                models = json.load(response).get("data", [])
            if any(item.get("id") == ALIAS for item in models):
                LOG.info("Model ready on %s", BASE)
                return
            raise RuntimeError("На порту Harness найден неожиданный идентификатор модели.")
        except urllib.error.HTTPError as error:
            if error.code != 503:
                raise RuntimeError(f"Сервер модели вернул HTTP {error.code}.") from error
        except (urllib.error.URLError, TimeoutError, ConnectionResetError):
            pass
        time.sleep(0.4)
    raise RuntimeError(f"Модель не загрузилась за 300 секунд. См. {MODEL_LOG}")


def launch_desktop(path, local_token):
    environment = os.environ.copy()
    environment["DSH_HOME"] = str(ROOT / "profile")
    environment["DSH_TELEMETRY_DISABLED"] = "1"
    environment["QWEN_HARNESS_LOCAL_TOKEN"] = local_token
    return subprocess.Popen(
        [str(path)], cwd=path.parent, env=environment,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def import_pending_archive():
    migration = ROOT / "migration"
    pending = migration / "desktop-import.pending"
    if not pending.is_file():
        return

    processes = subprocess.check_output(
        [str(Path(os.environ["SystemRoot"]) / "System32" / "tasklist.exe"),
         "/FI", "IMAGENAME eq DeepSeek Harness.exe", "/FO", "CSV", "/NH"],
        creationflags=CREATE_NO_WINDOW, timeout=12,
    )
    if b'"deepseek harness.exe"' in processes.lower():
        LOG.info("Desktop archive import is pending a full exit of DeepSeek Harness.")
        return

    archive = migration / "deepseek_data-qwen-harness-all-001.zip"
    if hashlib.sha256(archive.read_bytes()).hexdigest() != (
        "ee4e845be8b651e7fd1523cd627dcdf8c95d2fc9be02c1bbeaeb998eea50ed0f"
    ):
        raise RuntimeError("DeepSeek Harness archive digest does not match the verified import.")
    started = migration / "desktop-import.started"
    complete = migration / "desktop-import.complete"
    if started.exists() or complete.exists():
        raise RuntimeError("The archive import already ran or started. Check its report before retrying.")

    profile = ROOT / "profile"
    backup = migration / ("pre-import-workspaces-" + time.strftime("%Y%m%d-%H%M%S") + ".json")
    with backup.open("xb") as stream:
        stream.write((profile / "storages" / "workspace.json").read_bytes())
    pending.rename(started)
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    with (migration / "desktop-import.log").open("ab") as log:
        subprocess.run(
            [str(python), "-B", str(migration / "run_import.py"),
             "--dsh-home", str(profile), "--workspace", str(migration / "workspace"),
             "--archive", str(archive)],
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW, check=True,
        )
    started.rename(complete)
    LOG.info("Verified local archive import completed before desktop startup.")


def run_owner(kernel, activation, options):
    desktop = None if options.model_only else desktop_path()
    for path in (SERVER, MODEL):
        if not path.is_file():
            raise FileNotFoundError(f"Не найден установленный файл {path}")
    assert_qwenlocal_idle()
    with socket.socket() as probe:
        probe.settimeout(0.5)
        if probe.connect_ex(("127.0.0.1", 18481)) == 0:
            raise RuntimeError("Порт 18481 уже занят. Владелец этого процесса должен освободить порт.")
    local_token = token()
    (ROOT / "profile").mkdir(exist_ok=True)
    if desktop is not None:
        try:
            import_pending_archive()
        except (OSError, RuntimeError, subprocess.SubprocessError):
            LOG.exception("Local chat import needs attention. See the migration directory.")
    LOG.info(
        "Starting own model. Profile=Q3_K_M context=16384 device=Vulkan1 reserve=%sMiB "
        "sleep=120s priority=below-normal reasoning=off mode=%s",
        options.fit_reserve, "model-only" if options.model_only else "desktop",
    )
    LOG.info("Weights=%s; runtime=%s; DSH_HOME=%s", MODEL, SERVER, ROOT / "profile")
    job = require(kernel.CreateJobObjectW(None, None))
    process = None
    try:
        limits = ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = 0x00002000  # KILL_ON_JOB_CLOSE
        require(kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)))
        with MODEL_LOG.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                model_args(options), cwd=SERVER.parent, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                creationflags=CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS,
            )
        assign_model_job(kernel, job, process)
        LOG.info("Owned model PID=%s", process.pid)
        wait_for_model(process, local_token)
        app = launch_desktop(desktop, local_token) if desktop is not None else None
        if app is not None:
            LOG.info("Native desktop PID=%s executable=%s", app.pid, desktop)
        elif sys.stdout is not None:
            print(f"Local model ready at {BASE}/v1. Ctrl+C stops this launcher and its model.", flush=True)
        while True:
            if app is not None and app.poll() is not None:
                LOG.info("Native desktop exited with code=%s. Stopping owned model.", app.returncode)
                if app.returncode:
                    raise RuntimeError(f"DeepSeek Harness Desktop завершился с кодом {app.returncode}.")
                break
            if process.poll() is not None:
                raise RuntimeError(f"Сервер модели завершился с кодом {process.returncode}. См. {MODEL_LOG}")
            event = kernel.WaitForSingleObject(activation, 350)
            if event == WAIT_OBJECT_0:
                desktop = desktop or desktop_path()
                forwarded = launch_desktop(desktop, local_token)
                if app is None:
                    app = forwarded
                    LOG.info("Opened native desktop PID=%s from model-only session", app.pid)
                else:
                    LOG.info("Requested native activation using EXE PID=%s", forwarded.pid)
            elif event != WAIT_TIMEOUT:
                raise ctypes.WinError(ctypes.get_last_error())
    finally:
        # Only this job's child is affected. Other llama.cpp processes are never enumerated or killed.
        kernel.CloseHandle(job)
        if process is not None and process.poll() is None:
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=5)
        LOG.info("Owned model stopped.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-only", action="store_true")
    parser.add_argument("--fit-reserve", type=int, choices=(512, 768), default=768)
    options = parser.parse_args()
    if os.name != "nt":
        raise RuntimeError("Этот лаунчер предназначен для Windows.")
    ROOT.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[RotatingFileHandler(ROOT / "launcher.log", maxBytes=2 * 1024**2, backupCount=2, encoding="utf-8")],
    )
    kernel = windows_api()
    suffix = hashlib.sha256(str(ROOT).lower().encode()).hexdigest()[:24]
    activation = require(kernel.CreateEventW(None, False, False, "Local\\QwenHarnessActivate-" + suffix))
    mutex = None
    acquired = False
    try:
        mutex = require(kernel.CreateMutexW(None, False, "Local\\QwenHarnessOwner-" + suffix))
        result = kernel.WaitForSingleObject(mutex, 0)
        if result == WAIT_TIMEOUT:
            if not options.model_only:
                require(kernel.SetEvent(activation))
            LOG.info("Owner already running; native activation requested=%s", not options.model_only)
            return
        if result not in (WAIT_OBJECT_0, WAIT_ABANDONED):
            raise ctypes.WinError(ctypes.get_last_error())
        acquired = True
        run_owner(kernel, activation, options)
    finally:
        if acquired:
            kernel.ReleaseMutex(mutex)
        if mutex:
            kernel.CloseHandle(mutex)
        kernel.CloseHandle(activation)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        LOG.info("Launcher stopped by user.")
    except Exception as error:
        LOG.exception("Launcher failed")
        message = f"{error}\n\nЖурнал запуска\n{ROOT / 'launcher.log'}"
        if "--model-only" in sys.argv and sys.stderr is not None:
            print(message, file=sys.stderr)
        elif os.name == "nt":
            ctypes.windll.user32.MessageBoxW(None, message, "Qwen · DeepSeek Harness", 0x10)
        raise SystemExit(1)
