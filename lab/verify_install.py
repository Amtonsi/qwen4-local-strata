import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

WORK = Path(__file__).resolve().parent
APP = WORK.parent / "QwenLocal"
BASELINE = json.loads((WORK / "baseline-report.json").read_text(encoding="utf-8"))
RUNTIME_REPORT = json.loads((WORK / "runtime-report.json").read_text(encoding="utf-8"))
ASSETS = json.loads((WORK / "assets-report.json").read_text(encoding="utf-8"))
CHAT_ID = sys.argv[sys.argv.index("--chat-id") + 1] if "--chat-id" in sys.argv else None
PREVIOUS_PATH = WORK / "final-report.json"
PREVIOUS = json.loads(PREVIOUS_PATH.read_text(encoding="utf-8")) if PREVIOUS_PATH.exists() else {}
PORT = 18380
BASE = f"http://127.0.0.1:{PORT}"
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
CREATE_NO_WINDOW = 0x08000000
report = {
    "runtime": {},
    "text_ok": False,
    "vision_ok": False,
    "persistence_ok": False,
    "skills": {},
    "databases": {},
    "cleanup": "pending",
}
if PREVIOUS:
    report.update(PREVIOUS)
    report.pop("error", None)
    report["vision_ok"] = False
    report["databases"] = {}
    report["cleanup"] = "pending"


def request(path, body=None, timeout=60, raw=None):
    data = raw if raw is not None else (
        json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    )
    headers = {"Content-Type": "application/json"}
    if body is not None or raw is not None:
        headers.update({"X-Qwen-Local": "1", "Origin": BASE})
    url = path if path.startswith("http://") else BASE + path
    req = urllib.request.Request(url, data=data, headers=headers)
    return HTTP.open(req, timeout=timeout)


def call(path, body=None, timeout=60, raw=None):
    with request(path, body, timeout, raw=raw) as response:
        return json.load(response)


def send(chat_id, text, attachments=None):
    payload = {
        "chat_id": chat_id,
        "text": text,
        "role": "auto",
        "mode": "chat",
        "attachments": attachments or [],
    }
    for attempt in range(3):
        try:
            tokens = []
            errors = []
            with request("/api/send", payload, timeout=900) as response:
                for raw in response:
                    event = json.loads(raw)
                    if event.get("type") == "token":
                        tokens.append(event.get("text", ""))
                    elif event.get("type") == "error":
                        errors.append(event.get("message", ""))
                    elif event.get("type") == "done":
                        break
            if errors:
                raise RuntimeError("; ".join(errors))
            return "".join(tokens).strip()
        except urllib.error.HTTPError as error:
            if error.code != 409 or attempt == 2:
                raise
            time.sleep(5 * (attempt + 1))


def stop(process):
    try:
        call("/api/unload", {}, timeout=30)
    except Exception:
        pass
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(30)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(20)


def verify_skills():
    sys.path.insert(0, str(APP / "desk"))
    import skill_catalog

    entries = skill_catalog.manifest(APP / "desk")
    assert len(entries) == 9
    assert [item["id"] for item in entries if item["default"]] == ["project"]
    for item in entries:
        selected = skill_catalog.select("auto", item["test_prompt"], APP / "desk")
        assert selected["id"] == item["id"], (item["id"], selected["id"])
        instruction = (APP / "desk" / "skills" / item["instructions_file"]).read_text(
            encoding="utf-8"
        )
        assert 0 < len(instruction) <= 2400
    assert skill_catalog.select("auto", "", APP / "desk")["id"] == "project"
    report["skills"] = {
        "count": len(entries),
        "ids": [item["id"] for item in entries],
        "routing_ok": True,
        "instruction_limit_ok": True,
    }


def verify_approval_gate():
    original = Path(BASELINE["backup"]) / "desk" / "agent_runtime.py"
    deployed = APP / "desk" / "agent_runtime.py"
    pattern = re.compile(r'RULES = """(.*?)"""', re.S)
    before = pattern.search(original.read_text(encoding="utf-8")).group(1)
    after = pattern.search(deployed.read_text(encoding="utf-8")).group(1)
    assert before == after
    tools = (APP / "desk" / "agent_tools.py").read_text(encoding="utf-8")
    assert '"needs_approval"' in tools and "def approve(" in tools
    report["approval_gate_ok"] = True


def verify_databases():
    for path, before in BASELINE["databases"].items():
        with sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True) as db:
            integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
            counts = {
                name: db.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
                for (name,) in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
            }
        for table, old_count in before["counts"].items():
            assert counts[table] >= old_count, (path, table, old_count, counts[table])
        report["databases"][path] = {
            "integrity_check": integrity,
            "counts_preserved": True,
        }
        assert integrity == "ok"


def main():
    process = None
    try:
        version = subprocess.run(
            [str(APP / "runtime" / "llama-server.exe"), "--version"],
            cwd=APP / "runtime",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=True,
            timeout=30,
        ).stdout.strip()
        assert "13468" in version or "87a9305f0" in version
        report["runtime"]["version"] = version
        report["runtime"]["selected_mtp"] = RUNTIME_REPORT["selected_mtp"]
        report["runtime"]["base"] = {
            key: RUNTIME_REPORT["base"].get(key)
            for key in ("prompt_tps", "eval_tps", "elapsed_seconds", "ram_loaded_gb", "vram_loaded")
        }
        if "mtp" in RUNTIME_REPORT:
            report["runtime"]["mtp"] = {
                key: RUNTIME_REPORT["mtp"].get(key)
                for key in ("prompt_tps", "eval_tps", "elapsed_seconds", "ram_loaded_gb", "vram_loaded")
            }
        report["assets"] = ASSETS["assets"]
        verify_skills()
        verify_approval_gate()
        index = (APP / "desk" / "web" / "index.html").read_text(encoding="utf-8")
        assert "Qwen 4 · Локальный чат" in index
        shortcut_script = "[Environment]::GetFolderPath('Desktop')"
        desktop = Path(
            subprocess.check_output(
                ["powershell.exe", "-NoProfile", "-Command", shortcut_script], text=True
            ).strip()
        )
        report["shortcut"] = str(desktop / "Qwen 4 — Чат.lnk")
        assert Path(report["shortcut"]).is_file()

        log_path = WORK / "installed-server.log"
        env = os.environ.copy()
        env["QWEN_DESK_PORT"] = str(PORT)
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                [r"C:\Python314\python.exe", str(APP / "desk" / "server.py")],
                cwd=APP,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                creationflags=CREATE_NO_WINDOW,
            )
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(log_path.read_text(encoding="utf-8", errors="replace")[-8000:])
                try:
                    if call("/health", timeout=2).get("app") == "qwen-local-desk":
                        break
                except Exception:
                    pass
                time.sleep(0.5)
            else:
                raise TimeoutError("Installed QwenLocal did not start")

        if CHAT_ID:
            chat = CHAT_ID
            report["verification_chat"] = chat
        else:
            chat = call("/api/new", {"title": "Проверка Qwen4 2026-12-19"})["id"]
            report["verification_chat"] = chat
            text = send(chat, "Ответь одним коротким предложением: что такое локальная языковая модель?")
            report["text_response"] = text
            report["text_ok"] = bool(text) and any(
                "а" <= char.lower() <= "я" or char.lower() == "ё" for char in text
            )
            with request("/api/chat?" + urllib.parse.urlencode({"id": chat})) as response:
                persisted = json.load(response)
            assistant_text = "\n".join(
                message["content"] for message in persisted["messages"] if message["role"] == "assistant"
            )
            report["persistence_ok"] = text in assistant_text

        attachment = call(
            "/api/attachment?name=vision-fixture.png",
            timeout=120,
            raw=(WORK / "vision-fixture.png").read_bytes(),
        )
        vision = send(
            chat,
            "Какие два цвета видны слева и справа на приложенном изображении? Ответь кратко.",
            [{"id": attachment["id"]}],
        )
        report["vision_response"] = vision
        folded = vision.casefold()
        report["vision_ok"] = "крас" in folded and "син" in folded
        with request("http://127.0.0.1:18381/v1/models", timeout=30) as response:
            models = json.load(response)
        report["model_alias"] = models["data"][0]["id"]
        assert report["model_alias"] == "Qwen4-35B-A3B-Uncensored"
        assert report["text_ok"] and report["vision_ok"] and report["persistence_ok"]
        verify_databases()
    except Exception as error:
        report["error"] = str(error)
    finally:
        stop(process)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(1)
            report["port_18382_closed"] = sock.connect_ex(("127.0.0.1", 18382)) != 0
        report["cleanup"] = "stopped"
        (WORK / "final-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if "error" in report:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
