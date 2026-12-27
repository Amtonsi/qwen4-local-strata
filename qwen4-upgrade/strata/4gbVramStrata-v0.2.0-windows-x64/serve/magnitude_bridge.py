"""Magnitude backend for the Strata web UI, library and access controls."""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from serve import library as local_library
from serve import ide_tools, russian, runconfig, tool_api
from serve.documents import DocumentError, parse_uploaded_document
MAGNITUDE = Path(r"F:\LocalAI\magnitude\cli\0.3.50\magnitude-launcher.exe")
BASE = "http://127.0.0.1:10100/inference"
PORT = 18080
MODEL = "local:export-iq3_xxs:3798184e90aa"
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
PROCESS = None
CONFIG_PATH = None
CONFIG_LOCK = threading.Lock()


def cli_json(*args, timeout=60):
    result = subprocess.run([str(MAGNITUDE), *args], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "Magnitude CLI failed")
    return json.loads(result.stdout)


def models_payload():
    data = cli_json("models", "list", "--json")
    models = []
    for item in data.get("models", []):
        presentation = item.get("presentation") or {}
        residency = (item.get("acquisitionState") or {}).get("residencyState") or {}
        state = str(residency.get("_tag") or "Unloaded")
        ui_state = "loaded" if state in ("Ready", "Loaded") else "unloaded" if state in ("Stopped", "Unloaded") else state.lower()
        failure = residency.get("failure") or {}
        choice = item.get("contextChoice") or {}
        assessment = (item.get("servingState") or {}).get("assessment") or {}
        served = assessment.get("served") or {}
        label = " ".join(filter(None, [presentation.get("displayName"), presentation.get("variantLabel")]))
        if "heretic" in str(presentation.get("sourceLabel") or "").casefold():
            label = "Qwen4 35B A3B Heretic " + str(presentation.get("variantLabel") or "").strip()
        models.append({
            "id": item.get("modelId"),
            "name": label or item.get("modelId"),
            "display_name": label or item.get("modelId"),
            "status": ui_state,
            "state": ui_state,
            "current": state in ("Ready", "Loaded"),
            "context": choice.get("tokens") or served.get("contextLength"),
            "error": failure.get("message") or "",
            "problem": failure.get("message") or "",
        })
    return {"models": models}


def change_model(path, body):
    global MODEL
    model = str(body.get("model") or "").strip()
    if path.endswith("/load"):
        if not model:
            raise ValueError("Укажите модель")
        cli_json("models", "load", model, "--json")
        MODEL = model
        return {"ok": True, "model": model}
    cli_json("models", "stop", *( [model] if model else [] ), "--json")
    return {"ok": True}


def config_get():
    if not CONFIG_PATH:
        return 404, {"error": {"message": "this server was started without a run config"}}
    try:
        cfg = runconfig.load(CONFIG_PATH)
    except (OSError, ValueError) as error:
        return 500, {"error": {"type": "server_error", "message": f"the run config cannot be read: {error}"}}
    return 200, runconfig.view(cfg, CONFIG_PATH)


def config_post(body):
    if not CONFIG_PATH:
        return 404, {"error": {"message": "this server was started without a run config"}}
    try:
        with CONFIG_LOCK:
            cfg = runconfig.load(CONFIG_PATH)
            new, changed = runconfig.apply(cfg, body.get("set") if isinstance(body, dict) else None)
            if changed:
                runconfig.save(CONFIG_PATH, new)
    except (ValueError, SystemExit) as error:
        return 400, {"error": {"type": "invalid_request_error", "message": str(error)}}
    except OSError as error:
        return 500, {"error": {"type": "server_error", "message": f"the run config cannot be written: {error}"}}
    return 200, {**runconfig.view(new, CONFIG_PATH), "changed": changed}


def freefall_running():
    with socket.socket() as sock:
        sock.settimeout(.5)
        return sock.connect_ex(("127.0.0.1", 8765)) == 0


def mcp_status_payload():
    servers = []
    local_tools = tool_api.hub.template_tools()
    servers.append({"name": "Local PC tools", "transport": "local", "status": "ready",
                    "tools": local_tools})
    total = len(local_tools)
    ide_info = ide_tools.detect()
    ide_running = bool(ide_info.get("mcp_running"))
    ide_names = []
    ide_error = ""
    if ide_running:
        try:
            ide_names = ide_tools.list_tools()
        except (RuntimeError, OSError) as error:
            ide_error = str(error)
    servers.append({"name": "PyCharm MCP", "transport": "sse",
                    "status": "ready" if ide_running and not ide_error else ("failed" if ide_error else "offline"),
                    "tools": [{"name": name, "description": "Инструмент PyCharm MCP"} for name in ide_names],
                    "error": ide_error})
    total += len(ide_names)
    from serve import freefall_tools
    ff_error = ""
    try:
        ff_tools = freefall_tools.list_tools() if freefall_running() else []
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as error:
        ff_error = str(error)
        ff_tools = []
    servers.append({"name": "Freefall MCP", "transport": "stdio",
                    "status": "ready" if ff_tools else "offline", "tools": ff_tools,
                    "error": ff_error})
    total += len(ff_tools)
    return {"servers": servers, "tools": total,
            "settings": {**tool_api.hub.settings, "timeout_s": 120}}


def health_payload():
    loaded = False
    context = 4096
    try:
        models = models_payload().get("models", [])
        current = next((item for item in models if item.get("id") == MODEL), None)
        loaded = bool(current and current.get("current") and current.get("status") == "loaded")
        if current:
            context = int(current.get("context") or context)
    except (RuntimeError, OSError, ValueError, TypeError, subprocess.SubprocessError):
        pass
    if "export-iq2_xs" in MODEL:
        label = "Qwen4 35B-A3B Heretic IQ2_XS · Magnitude"
    elif "heretic" in MODEL or "export-iq3_xxs" in MODEL:
        label = "Qwen4 35B-A3B Heretic IQ3_XXS · Magnitude"
    else:
        label = "Qwen4 35B-A3B GSQ-RCO Q2_K_XL · Magnitude"
    return {"model": label, "max_context": context, "images": False, "loaded": loaded,
            "status": "ok" if loaded else "failed", "image_generation": False,
            "api_monitor": False, "api_key": False, "service": "magnitude"}


def restore_active_model():
    global MODEL
    try:
        current = next((item for item in models_payload().get("models", [])
                        if item.get("current") and item.get("status") == "loaded"), None)
        if current:
            MODEL = current["id"]
    except (RuntimeError, OSError, ValueError, TypeError, subprocess.SubprocessError):
        pass


def forward_chat_body(body):
    body = dict(body)
    body["model"] = MODEL
    if "reasoning_effort" not in body and "enable_thinking" not in body:
        body["reasoning_effort"] = "none"
    if "messages" in body:
        body["messages"] = russian.apply_russian(body["messages"], library=local_library.shared())
    return body


def ready():
    try:
        with HTTP.open(BASE + "/v1/models", timeout=3) as response:
            return response.status == 200
    except (urllib.error.URLError, TimeoutError):
        return False


def ensure_running():
    global PROCESS
    if ready():
        return None
    log_path = Path(r"F:\LocalAI\magnitude\service.log")
    with log_path.open("a", encoding="utf-8") as log:
        PROCESS = subprocess.Popen([str(MAGNITUDE), "serve"], cwd=MAGNITUDE.parent,
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        if ready():
            return PROCESS
        if PROCESS.poll() is not None:
            raise RuntimeError("Magnitude завершила запуск. Проверьте F:\\LocalAI\\magnitude\\service.log")
        time.sleep(1)
    raise TimeoutError("Magnitude не запустилась за 10 минут")


def stop_owned():
    global PROCESS
    if PROCESS is not None and PROCESS.poll() is None:
        subprocess.run(["taskkill", "/PID", str(PROCESS.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    PROCESS = None


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args):
        pass

    def json(self, status, value):
        raw = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _json(self, code, obj, headers=None):
        self.json(code, obj)

    def _authorized(self):
        return True

    def _own_page(self, what):
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            self._json(415, {"error": {"message": "send application/json"}})
            return False
        origin = self.headers.get("Origin", "").rstrip("/")
        host = self.headers.get("Host", "")
        if origin and origin not in (f"http://{host}", f"https://{host}"):
            self._json(403, {"error": {"message": f"{what} only from Strata's own page"}})
            return False
        return True

    def file(self, path, content_type):
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def proxy(self, path, body=None, content_type="application/json", streaming=False):
        data = body if body is not None else None
        request = urllib.request.Request(BASE + path, data=data,
                                         headers={"Content-Type": content_type})
        try:
            with HTTP.open(request, timeout=900) as response:
                status = response.status
                mime = response.headers.get("Content-Type", content_type)
                if streaming and status == 200:
                    self.send_response(status)
                    self.send_header("Content-Type", mime)
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("X-Accel-Buffering", "no")
                    self.end_headers()
                    self.close_connection = True
                    try:
                        for chunk in response:
                            self.wfile.write(chunk)
                            self.wfile.flush()
                    except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                        pass
                    return
                payload = response.read()
        except urllib.error.HTTPError as error:
            payload = error.read()
            status = error.code
            mime = error.headers.get("Content-Type", content_type)
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        path = self.path.split("?")[0].rstrip("/") or "/"
        if tool_api.handle_get(self) or local_library.handle_get(self):
            return
        if path == "/mcp":
            self.json(200, mcp_status_payload())
            return
        if path in ("/config", "/api/config"):
            status, payload = config_get()
            self.json(status, payload)
            return
        if path == "/api/models":
            try:
                self.json(200, models_payload())
            except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
                self.json(500, {"error": {"message": str(error)}})
            return
        if path == "/health":
            self.json(200, health_payload())
            return
        if path == "/v1/status":
            self.json(200, health_payload())
            return
        if path == "/":
            self.file(ROOT / "serve" / "web" / "index.html", "text/html; charset=utf-8")
            return
        if path.startswith("/web/"):
            name = path[len("/web/"):]
            types = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                     ".svg": "image/svg+xml", ".png": "image/png"}
            file = ROOT / "serve" / "web" / name
            if "/" in name or "\\" in name or file.suffix not in types or not file.is_file():
                self.json(404, {"error": {"message": "not found"}})
            else:
                self.file(file, types[file.suffix])
            return
        if path.startswith("/fonts/"):
            name = path[len("/fonts/"):]
            file = ROOT / "serve" / "web" / "fonts" / name
            if "/" in name or "\\" in name or not name.endswith(".woff2") or not file.is_file():
                self.json(404, {"error": {"message": "not found"}})
            else:
                self.file(file, "font/woff2")
            return
        self.proxy(self.path)

    def do_POST(self):
        path = self.path.split("?")[0].rstrip("/")
        if tool_api.handle_post(self) or local_library.handle_post(self):
            return
        if path in ("/config", "/api/config"):
            if not self._own_page("the run config can be changed"):
                return
            try:
                status, payload = config_post(json.loads(self._body() or b"{}"))
            except (ValueError, TypeError) as error:
                status, payload = 400, {"error": {"message": str(error)}}
            self.json(status, payload)
            return
        if path == "/api/documents/parse":
            self.document_parse()
            return
        if path in ("/api/models/load", "/api/models/unload"):
            if not self._own_page("the model can be switched"):
                return
            try:
                body = json.loads(self._body() or b"{}")
                self.json(200, change_model(path, body))
            except (RuntimeError, OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
                self.json(500, {"error": {"message": str(error)}})
            return
        raw = self._body()
        streaming = False
        if path == "/v1/chat/completions":
            try:
                body = forward_chat_body(json.loads(raw or b"{}"))
                streaming = bool(body.get("stream"))
                raw = json.dumps(body, ensure_ascii=False).encode()
            except (ValueError, TypeError) as error:
                self.json(400, {"error": {"message": str(error)}})
                return
        self.proxy(self.path, raw, streaming=streaming)

    def do_DELETE(self):
        self.proxy(self.path)

    def _body(self):
        length = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(length) if length else b""

    def document_parse(self):
        try:
            body = json.loads(self._body() or b"{}")
            filename = str(body.get("filename") or body.get("name") or "document")
            raw = body.get("data_base64") or body.get("data") or ""
            if raw.startswith("data:") and ";base64," in raw:
                raw = raw.split(",", 1)[1]
            import base64
            result = parse_uploaded_document(filename, str(body.get("mime") or ""),
                                             base64.b64decode(raw, validate=True), pages=body.get("pages") or "")
            self.json(200, result)
        except (DocumentError, ValueError, TypeError) as error:
            self.json(400, {"error": {"message": str(error)}})


def main():
    global CONFIG_PATH
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    CONFIG_PATH = args.config or None
    if CONFIG_PATH and Path(CONFIG_PATH).name == "strata-models.json":
        from serve.shared_runtime import serve_shared
        return serve_shared(sys.modules[__name__], args.port)
    ensure_running()
    restore_active_model()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"Strata + Magnitude: http://127.0.0.1:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        stop_owned()


if __name__ == "__main__":
    main()
