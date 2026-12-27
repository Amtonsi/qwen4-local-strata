"""Local semantic passage search. The archive owns text and passage identifiers."""
import atexit
from array import array
from itertools import batched
import json
import math
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import win32api
import win32con
import win32job

import memory_store as mem

APP = Path(__file__).resolve().parent.parent
MODEL = APP / "models" / "Qwen3-Embedding-0.6B-Q8_0.gguf"
SERVER = APP / "runtime" / "llama-server.exe"
DIMENSIONS = 256
MIN_SIMILARITY = 0.45
BATCH = 3
MIN_FREE_RAM = 2 * 1024**3
IDLE_SECONDS = 90
_http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_model_lock = threading.RLock()
_worker_lock = threading.Lock()
_stop_event = threading.Event()
_released = threading.Event()
_worker = None
_process = None
_job = None
_base = ""
_key = ""
_last_request = 0.0
_last_error = ""
_retry_after = 0.0
_state = "stopped"
_TABLE = "qwen_q8_mrl256_passages_v1"
_PASSAGE = ("SELECT k.id,k.message_id,m.chat_id,m.origin,m.role,m.created,c.title,c.source,k.start,"
            "substr(m.content,k.start+1,k.size) AS text FROM chunks k "
            "JOIN messages m ON m.id=k.message_id JOIN chats c ON c.id=m.chat_id ")


def _call(path, payload=None, timeout=40):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Authorization": "Bearer " + _key, "Content-Type": "application/json"}
    req = urllib.request.Request(_base + path, data=data, headers=headers)
    with _http.open(req, timeout=timeout) as r:
        return json.load(r)


def _shutdown_model():
    global _process, _job
    with _model_lock:
        if _process is not None and _process.poll() is None:
            _process.kill()
            _process.wait(10)
        _process = None
        if _job is not None:
            _job.Close()
            _job = None


def _ready():
    global _process, _job, _base, _key
    if _released.is_set() or _stop_event.is_set():
        raise InterruptedError("Индексирование приостановлено.")
    if _process is not None and _process.poll() is None:
        return
    _shutdown_model()
    if not SERVER.is_file() or not MODEL.is_file():
        raise FileNotFoundError("Отсутствует локальная модель эмбеддингов или llama-server.exe.")
    if win32api.GlobalMemoryStatusEx()["AvailPhys"] < MIN_FREE_RAM:
        raise MemoryError("Недостаточно свободной памяти для смыслового поиска.")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    _base = f"http://127.0.0.1:{port}"
    _key = secrets.token_urlsafe(32)
    cmd = [str(SERVER), "-m", str(MODEL), "--embedding", "--pooling", "last",
           "--host", "127.0.0.1", "--port", str(port), "--api-key", _key,
           "--device", "none", "-ngl", "0", "--no-op-offload", "--fit", "off",
           "-c", "2048", "-b", "2048", "-ub", "2048", "-np", "1", "-t", "2", "-tb", "2",
           "--poll", "0", "--poll-batch", "0", "--no-ui", "--cors-origins", "localhost", "--offline", "--cache-ram", "0",
           "--sleep-idle-seconds", str(IDLE_SECONDS)]
    try:
        _job = win32job.CreateJobObject(None, "QwenLocal-Embedding-" + secrets.token_hex(12))
        cfg = win32job.QueryInformationJobObject(_job, win32job.JobObjectExtendedLimitInformation)
        cfg["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(_job, win32job.JobObjectExtendedLimitInformation, cfg)
        _process = subprocess.Popen(cmd, cwd=SERVER.parent, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        handle = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, _process.pid)
        try:
            win32job.AssignProcessToJobObject(_job, handle)
        finally:
            handle.Close()
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline and not (_stop_event.is_set() or _released.is_set()):
            if _process.poll() is not None:
                raise RuntimeError("Локальный сервер эмбеддингов завершился при запуске.")
            try:
                if _call("/health", timeout=1).get("status") == "ok":
                    return
            except OSError:
                pass
            _stop_event.wait(0.2)
        raise TimeoutError("Истекло время загрузки локальной модели эмбеддингов.")
    except Exception:
        _shutdown_model()
        raise


def _embed(inputs):
    global _last_request
    # Each byte is at most one byte-fallback token. Leave room for the model's special tokens.
    clipped = [item.encode("utf-8")[:1980].decode("utf-8", "ignore") for item in inputs]
    with _model_lock:
        _ready()
        _last_request = time.monotonic()
        result = _call("/v1/embeddings", {"input": clipped, "encoding_format": "float"})
        _last_request = time.monotonic()
    rows = sorted(result["data"], key=lambda item: item["index"])
    if [r["index"] for r in rows] != list(range(len(clipped))):
        raise ValueError("Сервер эмбеддингов вернул неполный набор векторов.")
    normalized = []
    for item in rows:
        vector = item["embedding"][:DIMENSIONS]
        norm = math.hypot(*vector)
        if len(vector) != DIMENSIONS or not norm or not math.isfinite(norm):
            raise ValueError("Некорректный вектор смыслового индекса.")
        normalized.append(array("f", (v / norm for v in vector)))
    return normalized


def _remember_error(exc):
    global _last_error, _retry_after
    # Keep logs/status free of user text or local server response bodies.
    if isinstance(exc, (FileNotFoundError, MemoryError)) and exc.args and isinstance(exc.args[0], str):
        _last_error = exc.args[0]
    else:
        _last_error = "Смысловой поиск временно недоступен (" + type(exc).__name__ + ")."
    _retry_after = time.monotonic() + 30


def _index_batch():
    with mem._db() as db:
        # Cover different conversations early while a large historical archive backfills.
        uncovered = (f"WITH covered AS (SELECT DISTINCT m.chat_id FROM {_TABLE} v "
                     "JOIN chunks k ON k.id=v.chunk_id JOIN messages m ON m.id=k.message_id), "
                     "first_batch AS (SELECT max(k.id) AS chunk_id FROM chunks k "
                     "JOIN messages m ON m.id=k.message_id LEFT JOIN covered ON covered.chat_id=m.chat_id "
                     "WHERE covered.chat_id IS NULL GROUP BY m.chat_id ORDER BY chunk_id DESC LIMIT ?) ")
        pending = db.execute(uncovered + _PASSAGE + "JOIN first_batch f ON f.chunk_id=k.id", (BATCH,)).fetchall()
        if not pending:
            pending = db.execute(_PASSAGE + f"LEFT JOIN {_TABLE} v ON v.chunk_id=k.id "
                                 "WHERE v.chunk_id IS NULL ORDER BY k.id DESC LIMIT ?", (BATCH,)).fetchall()
    if not pending:
        return 0
    vectors = _embed([item["text"] for item in pending])
    with mem._db(True) as db:
        for item, vector in zip(pending, vectors):
            # Archive imports can edit/delete a message and reuse a chunk id during embedding.
            db.execute(f"INSERT OR IGNORE INTO {_TABLE}(chunk_id,vector) SELECT k.id,? "
                       "FROM chunks k JOIN messages m ON m.id=k.message_id "
                       "WHERE k.id=? AND m.id=? AND k.start=? AND m.origin=? AND m.chat_id=? "
                       "AND substr(m.content,k.start+1,k.size)=?",
                       (vector.tobytes(), item["id"], item["message_id"], item["start"],
                        item["origin"], item["chat_id"], item["text"]))
    return len(pending)


def _background():
    global _state, _last_error
    while not _stop_event.is_set():
        try:
            if _released.is_set():
                _state = "paused"
                _stop_event.wait(1)
                continue
            if not MODEL.is_file() or not SERVER.is_file():
                _state = "unavailable"
                _last_error = "Модель эмбеддингов или llama-server.exe не найдены."
                _stop_event.wait(15)
                continue
            service = sys.modules.get("chat_service")
            busy = getattr(service, "BUSY", None)
            if win32api.GlobalMemoryStatusEx()["AvailPhys"] < MIN_FREE_RAM:
                _state = "paused"
                _shutdown_model()
                _stop_event.wait(8)
                continue
            if busy is not None and busy.locked():
                _state = "paused"
                _stop_event.wait(1)
                continue
            if time.monotonic() < _retry_after:
                _state = "retry"
                _stop_event.wait(2)
                continue
            _state = "indexing"
            if _index_batch():
                _last_error = ""
                _stop_event.wait(0.15)
            else:
                _state = "ready"
                if time.monotonic() - _last_request > IDLE_SECONDS:
                    _shutdown_model()
                _stop_event.wait(4)
        except Exception as exc:
            if _released.is_set() or _stop_event.is_set():
                continue
            _state = "retry"
            _remember_error(exc)
            _shutdown_model()
            _stop_event.wait(2)
    _state = "stopped"


def start():
    global _worker
    with _worker_lock:
        if _worker is not None and _worker.is_alive():
            return
        with mem._db(True) as db:
            db.execute(f"CREATE TABLE IF NOT EXISTS {_TABLE} ("
                       "chunk_id INTEGER PRIMARY KEY REFERENCES chunks(id) ON DELETE CASCADE, "
                       "vector BLOB NOT NULL)")
        _stop_event.clear()
        _released.clear()
        _worker = threading.Thread(target=_background, name="qwen-semantic-index", daemon=True)
        _worker.start()


def _interrupt_model():
    # Cancel an in-flight embedding request before waiting for _model_lock.
    # The caller sets its pause/stop event first, so no new worker can load weights.
    proc = _process
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
        except OSError:
            if proc.poll() is None:
                raise
    _shutdown_model()


def release_memory():
    """Unload now, then keep background indexing paused until the next chat search."""
    global _state
    with _worker_lock:
        _released.set()
        _interrupt_model()
        _state = "paused"


def stop():
    global _worker
    with _worker_lock:
        _stop_event.set()
        _interrupt_model()
        if _worker is not None and _worker is not threading.current_thread():
            _worker.join(5)


def search(query, limit=5, chat_id=None, chat_ids=None, exclude_message_ids=(), filter_hits=None):
    """Return nearest archived passages. Exact search remains available during indexing."""
    if not query.strip() or not _worker or _stop_event.is_set() or limit <= 0:
        return []
    if _released.is_set():
        with _worker_lock:
            _released.clear()
    if chat_ids is not None:
        chat_ids = list(dict.fromkeys(chat_ids))
        if not chat_ids:
            return []
    if time.monotonic() < _retry_after or win32api.GlobalMemoryStatusEx()["AvailPhys"] < MIN_FREE_RAM:
        return []
    try:
        with mem._db() as db:
            if not db.execute(f"SELECT 1 FROM {_TABLE} LIMIT 1").fetchone():
                return []
        prompt = "Instruct: Retrieve past conversation passages that answer the user's question.\nQuery: "
        vector = _embed([prompt + query])[0]
        select = f"SELECT v.chunk_id,v.vector FROM {_TABLE} v"
        args = ()
        if chat_id is not None or chat_ids is not None:
            select += " JOIN chunks k ON k.id=v.chunk_id JOIN messages m ON m.id=k.message_id"
            if chat_id is not None:
                if chat_ids is not None and chat_id not in chat_ids:
                    return []
                select += " WHERE m.chat_id=?"
                args = (chat_id,)
            else:
                select += " WHERE m.chat_id IN (SELECT value FROM json_each(?))"
                args = (json.dumps(chat_ids),)
        with mem._db() as db:
            db.execute("BEGIN")
            scores = ((math.sumprod(vector, array("f", row[1])), row[0]) for row in db.execute(select, args))
            ranked=sorted((pair for pair in scores if pair[0]>=MIN_SIMILARITY),reverse=True)
            results = []
            cutoff=MIN_SIMILARITY
            seen=set(exclude_message_ids)
            question_key=" ".join(query.casefold().split()).rstrip(".?!")
            for group in batched(ranked,16):
                if group[0][0]<cutoff:
                    break
                candidates=[]
                for score,chunk_id in group:
                    item=db.execute(_PASSAGE+" WHERE k.id=?",(chunk_id,)).fetchone()
                    if not item or item["message_id"] in seen:
                        continue
                    if " ".join(item["text"].casefold().split()).rstrip(".?!")==question_key:
                        continue
                    candidates.append(dict(item,semantic_score=score))
                # Apply the relative threshold to eligible evidence. Repeated questions,
                # recent turns and retired sources must not set the baseline for all others.
                for item in filter_hits(candidates) if filter_hits else candidates:
                    score=item["semantic_score"]
                    if score<cutoff:
                        return results
                    if item["message_id"] in seen:
                        continue
                    if not results:
                        cutoff=max(cutoff,score-0.12)
                    results.append(item)
                    seen.add(item["message_id"])
                    if len(results)>=min(int(limit),64):
                        return results
            return results
    except Exception as exc:
        if not (_released.is_set() or _stop_event.is_set()):
            _remember_error(exc)
        return []


def stats():
    with mem._db() as db:
        total = db.execute("SELECT count(*) FROM chunks").fetchone()[0]
        table = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (_TABLE,)).fetchone()
        indexed = db.execute(f"SELECT count(*) FROM {_TABLE}").fetchone()[0] if table else 0
    return {"indexed": indexed, "total": total, "state": "paused" if _released.is_set() else _state, "error": _last_error}


atexit.register(stop)
