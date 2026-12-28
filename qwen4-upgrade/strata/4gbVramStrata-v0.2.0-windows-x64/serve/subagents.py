"""Asynchronous local subagents, executed sequentially to fit limited VRAM."""
from __future__ import annotations

import json
from serve.paths import WORKSPACE
from pathlib import Path
import threading
import time
import types
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = [
    {"name": "subagent_start", "description": "Запустить субагента с заданием и ролью; выполнение асинхронное и последовательное",
     "parameters": {"type": "object", "properties": {
         "prompt": {"type": "string", "description": "Задание субагенту"},
         "role": {"type": "string", "enum": ["coder", "explore", "plan", "review", "documents", "video"], "default": "coder"},
         "workspace": {"type": "string", "description": "Рабочая папка субагента"}}, "required": ["prompt"]}},
    {"name": "subagent_list", "description": "Показать всех субагентов и их состояние",
     "parameters": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "subagent_status", "description": "Получить состояние и результат субагента по id",
     "parameters": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
    {"name": "subagent_cancel", "description": "Отменить субагента в очереди или запросить остановку выполняющегося",
     "parameters": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
]


class SubagentManager:
    def __init__(self, start_worker=True):
        self.start_worker = start_worker
        self.tasks = {}
        self.lock = threading.RLock()
        self.worker = None

    def routes(self):
        server = types.SimpleNamespace(name="subagents")
        return {tool["name"]: (server, tool["name"]) for tool in SCHEMAS}

    def start(self, prompt, role="coder", workspace=WORKSPACE):
        if not str(prompt).strip():
            raise ValueError("Задание субагенту не должно быть пустым")
        if role not in ("coder", "explore", "plan", "review", "documents", "video"):
            raise ValueError("Неизвестная роль субагента")
        task = {"id": "sub-" + uuid.uuid4().hex[:12], "prompt": str(prompt), "role": role,
                "workspace": str(workspace), "status": "queued", "created": time.time(), "result": None}
        with self.lock:
            self.tasks[task["id"]] = task
            if self.start_worker:
                self._ensure_worker()
        return dict(task)

    def list(self):
        with self.lock:
            return sorted((dict(task) for task in self.tasks.values()), key=lambda task: task["created"], reverse=True)

    def status(self, id):
        with self.lock:
            if id not in self.tasks:
                raise ValueError("Субагент не найден")
            return dict(self.tasks[id])

    def cancel(self, id):
        with self.lock:
            task = self.tasks.get(id)
            if task is None:
                raise ValueError("Субагент не найден")
            if task["status"] == "queued":
                task["status"] = "cancelled"
            elif task["status"] == "running":
                task["cancel_requested"] = True
            return dict(task)

    def _ensure_worker(self):
        if self.worker is None or not self.worker.is_alive():
            self.worker = threading.Thread(target=self._loop, name="strata-subagents", daemon=True)
            self.worker.start()

    def _loop(self):
        while True:
            with self.lock:
                task = next((item for item in self.tasks.values() if item["status"] == "queued"), None)
                if task is not None:
                    task["status"] = "running"
                    task["started"] = time.time()
            if task is None:
                return
            try:
                result = self._run(task)
                with self.lock:
                    if task.get("cancel_requested"):
                        task["status"] = "cancelled"
                    else:
                        task["status"] = "done"
                        task["result"] = result
            except Exception as error:
                with self.lock:
                    task["status"] = "error"
                    task["result"] = str(error)
            finally:
                with self.lock:
                    task["finished"] = time.time()

    @staticmethod
    def _run(task):
        instructions = (
            "Ты субагент Strata. Отвечай на русском. Выполняй только назначенную задачу в указанной рабочей папке. "
            "Не выдумывай действия, файлы или результаты проверок. Сообщи конкретный результат и ограничения. "
            f"Роль: {task['role']}. Рабочая папка: {task['workspace']}."
        )
        body = json.dumps({"model": "local", "temperature": 0.2, "max_tokens": 1200,
                           "messages": [{"role": "system", "content": instructions},
                                        {"role": "user", "content": task["prompt"]}]}, ensure_ascii=False).encode()
        request = urllib.request.Request("http://127.0.0.1:18080/v1/chat/completions", body,
                                         {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=900) as response:
            answer = json.load(response)
        return answer["choices"][0]["message"]["content"]


_shared = None


def shared():
    global _shared
    if _shared is None:
        _shared = SubagentManager()
    return _shared
