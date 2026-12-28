"""On-demand JetBrains IDE discovery, launch and MCP tools."""
from __future__ import annotations

import http.client
import json
from pathlib import Path
import socket
import subprocess
import threading
import time

from serve.paths import path
PYCHARM = path("pycharm", Path("C:/Program Files/JetBrains/PyCharm 2025.3.1/bin/pycharm64.exe"))
HOST = "127.0.0.1"
PORT = 64342
MCP_URL = f"http://{HOST}:{PORT}/sse"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def detect():
    with socket.socket() as sock:
        sock.settimeout(1)
        running = sock.connect_ex((HOST, PORT)) == 0
    return {"pycharm": str(PYCHARM) if PYCHARM.is_file() else None,
            "installed": PYCHARM.is_file(), "mcp_url": MCP_URL, "mcp_running": running}


class SseMcp:
    def __init__(self):
        self.next_id = 0
        self.client = http.client.HTTPConnection(HOST, PORT, timeout=20)
        self.response = None
        try:
            self.client.request("GET", "/sse", headers={"Accept": "text/event-stream"})
            self.response = self.client.getresponse()
            if self.response.status != 200:
                raise RuntimeError(f"PyCharm MCP HTTP {self.response.status}")
            self.endpoint = self._event(10)
            if not self.endpoint.startswith("/") or self.endpoint.startswith("//"):
                raise RuntimeError("Неверный адрес MCP в PyCharm.")
            self.call("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                     "clientInfo": {"name": "Qwen 4 Strata", "version": "1.0"}})
            self.call("notifications/initialized", notification=True)
        except Exception:
            self.close()
            raise

    def _event(self, timeout):
        # One JSON-RPC request at a time. Never leave a reader blocking close() on Windows.
        lines = []
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.client.sock:
                self.client.sock.settimeout(max(.05, end-time.monotonic()))
            raw = self.response.readline()
            if not raw:
                raise ConnectionError("PyCharm MCP закрыл поток событий")
            line = raw.decode("utf8").rstrip("\r\n")
            if line.startswith("data:"):
                lines.append(line[5:].lstrip())
            if not line and lines:
                return "\n".join(lines)
        raise TimeoutError("Истекло время ожидания события MCP")

    def call(self, method, params=None, notification=False):
        self.next_id += 1
        body = {"jsonrpc": "2.0", "method": method}
        if not notification:
            body["id"] = self.next_id
        if params is not None:
            body["params"] = params
        post = http.client.HTTPConnection(HOST, PORT, timeout=20)
        try:
            post.request("POST", self.endpoint, body=json.dumps(body), headers={"Content-Type": "application/json"})
            with post.getresponse() as response:
                response.read()
                if response.status not in (200, 202):
                    raise RuntimeError(f"PyCharm MCP HTTP {response.status}")
        finally:
            post.close()
        if notification:
            return None
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            event = json.loads(self._event(deadline-time.monotonic()))
            if event.get("id") == self.next_id:
                if "error" in event:
                    raise RuntimeError(event["error"])
                return event.get("result", event)
        raise TimeoutError(method)

    def close(self):
        if self.response:
            self.response.close()
        self.client.close()


_session_lock = threading.Lock()
_session = None


def _rpc(method, params):
    global _session
    with _session_lock:
        for attempt in range(2):
            try:
                if _session is None:
                    _session = SseMcp()
                return _session.call(method, params)
            except (OSError, RuntimeError, http.client.HTTPException, ValueError) as error:
                if _session:
                    _session.close()
                    _session = None
                # Never automatically repeat an action that may have side effects.
                if attempt or method != "tools/list":
                    raise RuntimeError(f"PyCharm MCP: {error}") from error


def list_tools():
    return [tool["name"] for tool in _rpc("tools/list", {}).get("tools", [])]


def call_tool(name, arguments=None):
    return _rpc("tools/call", {"name": name, "arguments": arguments or {}})


def open_project(path):
    project = Path(path).resolve()
    if not project.is_dir():
        raise NotADirectoryError(project)
    if not PYCHARM.is_file():
        raise FileNotFoundError(PYCHARM)
    subprocess.Popen([str(PYCHARM), str(project)], creationflags=NO_WINDOW)
    return {"opened": str(project), "ide": "PyCharm"}


def open_file(path, project_path=None):
    file = Path(path).resolve()
    if not file.is_file():
        raise FileNotFoundError(file)
    arguments = {"filePath": str(file)}
    if project_path:
        arguments["projectPath"] = str(Path(project_path).resolve())
    return call_tool("open_file_in_editor", arguments)
