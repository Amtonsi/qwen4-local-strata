from contextlib import contextmanager
import http.client
import hashlib
import io
import json
import os
from pathlib import Path
import re
import select
import subprocess
import threading
import time
import urllib.error
import urllib.request

APP = Path(__file__).resolve().parents[1]
NAME = "qwen-local"
BASE = "http://127.0.0.1:18080"
HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
LOCK = threading.RLock()
CONTEXT_SIZE = 8192
active_context = CONTEXT_SIZE
active_profile = "local"
profiles = []
loading = False


def next_profile():
    return active_profile


def headers_for(session=None):
    headers={'Content-Type':'application/json'}
    if session is not None:
        headers['X-Session-Id']=hashlib.sha256(str(session).encode('utf8')).hexdigest()
    return headers


def request(path, body=None, timeout=8, session=None):
    raw = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=raw, headers=headers_for(session))
    return HTTP.open(req, timeout=timeout)


def call(path, body=None, timeout=8):
    with request(path, body, timeout) as response:
        return json.load(response)


def state():
    global active_context, active_profile, profiles
    try:
        health = call("/health", timeout=3)
        active_context = int(health["max_context"])
        active_profile = health["model_id"]
        profiles = call("/api/models", timeout=3)["models"]
        return "loaded" if health["loaded"] else health["status"]
    except (OSError, KeyError, ValueError):
        return "unloaded"


def ensure_bridge():
    try:
        health = call("/health", timeout=2)
    except OSError:
        subprocess.Popen(["wscript.exe",str(APP.parent/"scripts/start_strata.vbs")],
                         creationflags=subprocess.CREATE_NO_WINDOW)
        for _ in range(80):
            time.sleep(.25)
            try:
                health = call("/health",timeout=2)
                break
            except OSError:
                pass
        else:
            raise RuntimeError("Служба Strata на порту 18080 не отвечает.")
    if health.get("service") != "llama.cpp CUDA":
        raise RuntimeError("Порт 18080 занят другой службой.")
    return health


def select_model(key):
    with LOCK:
        ensure_bridge()
        result=call("/api/models/load",{"model":key},260)
        state()
        return result


def start(vision=False, cancelled=None):
    with LOCK:
        if cancelled is not None and cancelled.is_set():
            raise InterruptedError
        health=ensure_bridge()
        if vision and not health.get("images"):
            raise ValueError("Для анализа изображений выберите обычную Qwen4 GSQ-RCO в меню модели.")
        if not health["loaded"]:
            if health["status"]!="loading":
                select_model(health["model_id"])
            else:
                for _ in range(500):
                    if cancelled is not None and cancelled.is_set():
                        raise InterruptedError
                    if state()!="loading":
                        break
                    time.sleep(.5)
        if state()!="loaded":
            raise RuntimeError("Модель не загрузилась. Проверьте состояние Strata.")


def unload():
    if state()=="loaded":
        return call("/api/models/unload",{"model":active_profile},35)


def count_tokens(text):
    return len(call("/tokenize", {"content":text,"add_special":False},30)["tokens"])


@contextmanager
def cancellable_completion(payload, cancelled, session=None):
    """Use the local model HTTP stream and interrupt a blocked read on Stop."""
    if cancelled.is_set():
        raise InterruptedError
    connection = http.client.HTTPConnection("127.0.0.1", 18080, timeout=8)

    def response_class(transport, *args, **kwargs):
        response = http.client.HTTPResponse(transport, *args, **kwargs)
        response.fp.close()
        response.fp = io.BufferedReader(CancellableReader(transport, cancelled))
        return response

    connection.response_class = response_class
    try:
        connection.request("POST", "/v1/chat/completions", json.dumps(payload, ensure_ascii=False).encode(),
                           {**headers_for(session), "Connection": "close"})
        with connection.getresponse() as response:
            if response.status >= 400:
                reason = response.read(2000).decode(errors="replace")
                raise RuntimeError(f"Qwen HTTP {response.status}: {reason}")
            yield response
        if cancelled.is_set():
            raise InterruptedError
    except (OSError, http.client.HTTPException) as error:
        if cancelled.is_set():
            raise InterruptedError from None
        raise RuntimeError("Локальный сервер модели прервал ответ.") from error
    finally:
        connection.close()


class CancellableReader(io.RawIOBase):
    def __init__(self, transport, cancelled):
        super().__init__()
        self.transport = transport
        self.reader = transport.makefile("rb", buffering=0)
        self.cancelled = cancelled
        self.deadline = time.monotonic() + 600

    def readable(self):
        return True

    def readinto(self, buffer):
        while not self.cancelled.is_set():
            if time.monotonic() >= self.deadline:
                raise TimeoutError("Local completion exceeded its time limit")
            if select.select([self.transport], [], [], .12)[0]:
                return self.reader.readinto(buffer)
        raise InterruptedError

    def close(self):
        self.reader.close()
        super().close()


def chat(messages, max_tokens=1400, temperature=.55, response_format=None, cancelled=None, session=None):
    start(vision=any(isinstance(m.get("content"),list) and any(p.get("type")=="image_url" for p in m["content"]) for m in messages),
          cancelled=cancelled)
    if active_context<=2048:
        max_tokens=min(max_tokens,512)
    elif active_context==4096:
        max_tokens=min(max_tokens,768)
    payload={"model":NAME,"messages":messages,"max_tokens":max_tokens,"temperature":temperature,
             "stream":True,"chat_template_kwargs":{"enable_thinking":False}}
    if response_format:
        payload["response_format"]=response_format
    try:
        channel = (request("/v1/chat/completions",payload,600,session) if cancelled is None
                   else cancellable_completion(payload,cancelled,session))
        with channel as response:
            for line in response:
                if not line.startswith(b"data:"): continue
                value=line[5:].strip()
                if value==b"[DONE]": break
                event=json.loads(value)
                if event.get("error"): raise RuntimeError(str(event["error"]))
                choices=event.get("choices",[])
                if choices:
                    text=choices[0].get("delta",{}).get("content")
                    if text: yield text
    except urllib.error.HTTPError as error:
        reason=error.read(2000).decode(errors="replace")
        raise RuntimeError(f"Qwen HTTP {error.code}: {reason}") from error
