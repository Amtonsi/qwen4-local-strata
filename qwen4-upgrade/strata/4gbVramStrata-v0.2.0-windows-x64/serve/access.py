"""Three local PC access modes: none, per-action approval, or full access."""
from __future__ import annotations

import json
from pathlib import Path
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT.parent / "strata-data" / "access.json"
MODES = {"none", "ask", "full"}


class AccessManager:
    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.pending = {}
        try:
            self.mode = json.loads(self.path.read_text(encoding="utf-8"))["mode"]
            if self.mode not in MODES:
                raise ValueError
        except (OSError, ValueError, KeyError):
            self.mode = "ask"

    def set_mode(self, mode):
        if mode not in MODES:
            raise ValueError("Режим должен быть none, ask или full")
        with self.lock:
            self.mode = mode
            self.path.write_text(json.dumps({"mode": mode}, ensure_ascii=False), encoding="utf-8")
            if mode == "none":
                self.pending.clear()
        return self.mode

    def call(self, name, arguments, executor):
        if self.mode == "none":
            return {"ok": False, "text": "Доступ к ПК запрещён выбранным режимом.", "chars": 0, "truncated": False, "ms": 0}
        if self.mode == "full":
            return executor(name, arguments)
        with self.lock:
            action_id = uuid.uuid4().hex
            self.pending[action_id] = {"id": action_id, "tool": name, "arguments": arguments,
                                       "created": time.time(), "expires": time.time() + 900}
            return {"ok": False, "needs_approval": True, "action_id": action_id,
                    "text": f"Действие {name} ожидает подтверждения пользователя.", "chars": 0, "truncated": False, "ms": 0}

    def approve(self, action_id, executor):
        with self.lock:
            action = self.pending.pop(action_id, None)
        if action is None or action["expires"] < time.time():
            raise ValueError("Разрешение неизвестно, уже использовано или истекло")
        return executor(action["tool"], action["arguments"])

    def deny(self, action_id):
        with self.lock:
            existed = self.pending.pop(action_id, None) is not None
        if not existed:
            raise ValueError("Разрешение неизвестно или уже закрыто")
        return {"ok": True, "denied": action_id}

    def snapshot(self):
        with self.lock:
            return {"mode": self.mode, "pending": list(self.pending.values())}
