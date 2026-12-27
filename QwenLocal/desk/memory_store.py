"""Local conversation library. Each operation uses an independent SQLite connection."""

import contextlib
import hashlib
import json
import os
import re
import sqlite3
import threading
import uuid
from compression import zstd
from datetime import datetime, timezone
from pathlib import Path


_path = None
_sync_lock = threading.RLock()
_schema = """
CREATE TABLE IF NOT EXISTS chats (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, source TEXT NOT NULL, updated TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS chats_updated ON chats(updated DESC);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY, chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    origin TEXT NOT NULL, position INTEGER NOT NULL, role TEXT NOT NULL,
    content TEXT NOT NULL, created TEXT NOT NULL, UNIQUE(chat_id,origin)
);
CREATE INDEX IF NOT EXISTS message_order ON messages(chat_id,position,id);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY, message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    start INTEGER NOT NULL, size INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS chunk_message ON chunks(message_id);
CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(body,title,tokenize='unicode61');
CREATE TRIGGER IF NOT EXISTS remove_chunk AFTER DELETE ON chunks BEGIN
    DELETE FROM memory_fts WHERE rowid=old.id;
END;
CREATE TABLE IF NOT EXISTS checkpoints (
    key TEXT PRIMARY KEY, chat_id TEXT, cursor INTEGER DEFAULT 0, size INTEGER DEFAULT 0,
    mtime INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS native_snapshots (
    chat_id TEXT PRIMARY KEY REFERENCES chats(id) ON DELETE CASCADE, digest TEXT NOT NULL
);
"""


def _utc(value=None):
    if value is None:
        dt = datetime.now(timezone.utc)
    elif isinstance(value, (int, float)):
        dt = datetime.fromtimestamp(value / 1000 if abs(value) > 10**11 else value, timezone.utc)
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return _utc()
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@contextlib.contextmanager
def _db(write=False):
    if _path is None:
        raise RuntimeError("Call memory_store.initialize(db_path) first.")
    db = sqlite3.connect(_path, timeout=30)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        if write:
            db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    finally:
        db.close()


def initialize(db_path: Path):
    global _path
    _path = Path(db_path).expanduser().resolve()
    _path.parent.mkdir(parents=True, exist_ok=True)
    with _db() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(_schema)


def _fold(text):
    return text.casefold().replace("ё", "е")


def _chunk_ranges(text):
    start = 0
    while start < len(text):
        end = min(start + 1400, len(text))
        if end < len(text):
            boundary = max(text.rfind("\n", start + 900, end), text.rfind(" ", start + 900, end))
            if boundary > start:
                end = boundary + 1
        yield start, end
        if end == len(text):
            return
        start = end - 160


def _put_chat(db, chat_id, title, source, updated):
    old = db.execute("SELECT title FROM chats WHERE id=?", (chat_id,)).fetchone()
    db.execute("""INSERT INTO chats VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET
               title=excluded.title,updated=max(chats.updated,excluded.updated)""",
               (chat_id, title, source, updated))
    if old and old["title"] != title:
        db.execute("""UPDATE memory_fts SET title=? WHERE rowid IN (SELECT k.id FROM chunks k
                   JOIN messages m ON m.id=k.message_id WHERE m.chat_id=?)""", (_fold(title), chat_id))


def _put_message(db, chat_id, title, key, pos, role, content, created):
    old = db.execute("SELECT id,role,content FROM messages WHERE chat_id=? AND origin=?",
                     (chat_id, key)).fetchone()
    if old and old["content"] == content and old["role"] == role:
        db.execute("UPDATE messages SET position=?,created=? WHERE id=?", (pos, created, old["id"]))
        return old["id"]
    if old:
        db.execute("DELETE FROM chunks WHERE message_id=?", (old["id"],))
        db.execute("UPDATE messages SET position=?,role=?,content=?,created=? WHERE id=?",
                   (pos, role, content, created, old["id"]))
        msg_id = old["id"]
    else:
        msg_id = db.execute("""INSERT INTO messages(chat_id,origin,position,role,content,created)
                            VALUES(?,?,?,?,?,?)""",
                            (chat_id, key, pos, role, content, created)).lastrowid
    for start, end in _chunk_ranges(content):
        chunk_id = db.execute("INSERT INTO chunks(message_id,start,size) VALUES(?,?,?)",
                              (msg_id, start, end-start)).lastrowid
        db.execute("INSERT INTO memory_fts(rowid,body,title) VALUES(?,?,?)",
                   (chunk_id, _fold(content[start:end]), _fold(title)))
    return msg_id


def list_chats(limit=None, offset=0):
    """Newest active conversation first. Optionally page with limit and offset."""
    with _db() as db:
        return [dict(r) for r in db.execute("""SELECT id,title,source,updated FROM chats
                ORDER BY updated DESC,id LIMIT ? OFFSET ?""",
                (-1 if limit is None else max(0, int(limit)), max(0, int(offset))))]


def new_chat(title="Новый чат"):
    chat_id = "qwen:" + str(uuid.uuid4())
    with _db(True) as db:
        _put_chat(db, chat_id, str(title or "Новый чат"), "qwen", _utc())
    return chat_id


def add_message(chat_id, role, content):
    if role not in ("user", "assistant") or not isinstance(content, str) or not content.strip():
        raise ValueError("Expected a non-empty user or assistant message.")
    with _db(True) as db:
        chat = db.execute("SELECT source,title FROM chats WHERE id=?", (chat_id,)).fetchone()
        if not chat or chat["source"] != "qwen":
            raise ValueError("Messages can only be added to an existing local Qwen chat.")
        pos = db.execute("SELECT max(0,coalesce(max(position),0))+1 FROM messages WHERE chat_id=?",
                         (chat_id,)).fetchone()[0]
        now = _utc()
        db.execute("UPDATE chats SET updated=? WHERE id=?", (now, chat_id))
        title = chat["title"]
        if role == "user" and pos == 1 and title == "Новый чат":
            title = " ".join(content.split())[:90]
            db.execute("UPDATE chats SET title=? WHERE id=?", (title, chat_id))
        return _put_message(db, chat_id, title, str(uuid.uuid4()), pos, role, content, now)


def import_native(external_id, title, messages):
    """Upsert a llama.cpp IndexedDB conversation's visible branch. Return its stable local chat ID.

    Native rows sort before any local replies. Refreshing a native snapshot may
    shorten or edit its branch while preserving replies subsequently made here.
    """
    if not isinstance(external_id, str) or not external_id.strip() or len(external_id) > 512:
        raise ValueError("Invalid llama.cpp conversation ID.")
    if not isinstance(messages, list):
        raise ValueError("Expected a list of messages.")
    chat_id = "qwen:native:" + external_id
    title = str(title or "Чат llama.cpp")
    clean = []
    for item in messages:
        if not isinstance(item, dict):
            raise ValueError("Invalid llama.cpp message.")
        role = item.get("role")
        if role not in ("user", "assistant") or item.get("isSynthetic"):
            continue
        body = item.get("content")
        if not isinstance(body, str):
            raise ValueError("Invalid llama.cpp message body.")
        if role == "assistant":
            body = re.sub(r"^\s*<think>[\s\S]*?(?:</think>|\Z)\s*", "", body)
        if body.strip():
            clean.append((role, body, item.get("created") or item.get("timestamp")))
    digest = hashlib.sha256(json.dumps([title, clean], ensure_ascii=False).encode("utf8")).hexdigest()
    with _db(True) as db:
        previous = db.execute("SELECT digest FROM native_snapshots WHERE chat_id=?", (chat_id,)).fetchone()
        if previous and previous[0] == digest:
            return chat_id
        last_date = next((stamp for _, _, stamp in reversed(clean) if stamp), None)
        now = _utc(last_date)
        _put_chat(db, chat_id, title, "qwen", now)
        base = -(1 << 52)
        for n, (role, body, created) in enumerate(clean):
            _put_message(db, chat_id, title, "native:" + str(n), base + n, role, body, _utc(created or now))
        db.execute("DELETE FROM messages WHERE chat_id=? AND position>=? AND position<0", (chat_id, base + len(clean)))
        db.execute("INSERT OR REPLACE INTO native_snapshots VALUES(?,?)", (chat_id, digest))
    return chat_id


_message_select = "SELECT id,chat_id,origin,role,content,created FROM messages WHERE chat_id=?"


def get_messages(chat_id, limit=None, offset=0):
    """Chronological messages. Optional limit and offset count from the beginning."""
    with _db() as db:
        return [dict(r) for r in db.execute(_message_select + " ORDER BY position,id LIMIT ? OFFSET ?",
                (chat_id, -1 if limit is None else max(0, int(limit)), max(0, int(offset))))]


def recent_messages(chat_id, limit=20):
    """Latest N messages, returned in chronological order."""
    with _db() as db:
        rows = db.execute(_message_select + " ORDER BY position DESC,id DESC LIMIT ?",
                          (chat_id, max(0, int(limit)))).fetchall()
        return [dict(r) for r in reversed(rows)]


_stop_words = set("""что кто как какое какой какая какие когда где есть это этот эти про для
    или мне меня мой мои нашем наших нашу наш наша помнишь вспомни найди покажи расскажи
    пожалуйста чате чатах чат диалоге раньше ранее говорили обсуждали было были был была
    the that which from about what when where how which chat find tell remember our was
    with and this please""".split())


def search(query, limit=8, chat_id=None, chat_ids=None):
    """Rank matching passages, linked to their parent conversation and full message."""
    terms = re.findall(r"[^\W_]+", _fold(str(query)), re.UNICODE)
    distinct = list(dict.fromkeys(t for t in terms if t not in _stop_words and len(t) > 1))
    if not distinct:
        distinct = list(dict.fromkeys(terms))
    if not distinct or int(limit) <= 0:
        return []
    expressions = []
    for term in distinct[:32]:
        # Retain the complete stem for short acronyms; prefix search covers Russian inflection.
        if re.fullmatch("[а-я]{6,}", term):
            term = re.sub("(иями|ями|ами|ого|его|ому|ему|ыми|ими|ая|яя|ой|ый|ий|ое|ие|ые|ов|ам|ах|ях|ом|ем|у|ю|а|я|ы|и|е|ь)$", "", term)
        expressions.append('"' + term[:128] + '"*')
    expression = " OR ".join(dict.fromkeys(expressions))
    sql = """SELECT k.message_id,m.chat_id,m.origin,c.title,c.source,m.role,m.created,k.start,
                    substr(m.content,k.start+1,k.size) AS text,bm25(memory_fts,1.0,0.65) AS score
             FROM memory_fts JOIN chunks k ON k.id=memory_fts.rowid
             JOIN messages m ON m.id=k.message_id JOIN chats c ON c.id=m.chat_id
             WHERE memory_fts MATCH ?"""
    args = [expression]
    if chat_id is not None:
        sql += " AND m.chat_id=?"
        args.append(chat_id)
    if chat_ids is not None:
        sql += " AND m.chat_id IN (SELECT value FROM json_each(?))"
        args.append(json.dumps(list(chat_ids)))
    sql += " ORDER BY score,c.updated DESC,k.id DESC LIMIT ?"
    args.append(min(int(limit), 256))
    with _db() as db:
        return [dict(r) for r in db.execute(sql, args)]


def stats():
    with _db() as db:
        counts = {"chats": 0, "messages": 0, "chunks": db.execute("SELECT count(*) FROM chunks").fetchone()[0]}
        for source in ("qwen", "codex", "chatgpt"):
            counts[source + "_chats"] = counts[source + "_messages"] = 0
        for source, n in db.execute("SELECT source,count(*) FROM chats GROUP BY source"):
            counts[source + "_chats"] = n
            counts["chats"] += n
        for source, n in db.execute("SELECT c.source,count(*) FROM messages m JOIN chats c ON c.id=m.chat_id GROUP BY c.source"):
            counts[source + "_messages"] = n
            counts["messages"] += n
        return counts


_secrets = re.compile(r"\b(?:sk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{22,}|AKIA[A-Z0-9]{16}|AIza[0-9A-Za-z_-]{35}|xox[baprs]-[A-Za-z0-9-]{15,})\b")
_assigned_secret = re.compile(r'''(?im)(\b(?:authorization\s*:\s*bearer|(?:api[-_]?key|access[-_]?token|refresh[-_]?token|password|пароль|токен)["']?\s*[:=])\s*["']?)([^\s"',;}\]]{4,})''')
_private_key = re.compile(r"-----BEGIN ([A-Z ]*PRIVATE KEY)-----[\s\S]*?(?:-----END \1-----|\Z)")
_context_block = re.compile(r"<(environment_context|in-app-browser-context|ide_context|app-context|turn_aborted|user_instructions|permissions instructions|collaboration_mode|subagent_notification|skill|system-reminder)(?:\s[^>]*)?>[\s\S]*?(?:</\1>|\Z)", re.I)


def _redact(value):
    value = _private_key.sub("[закрытый ключ скрыт]", value)
    value = _secrets.sub("[секрет скрыт]", value)
    return _assigned_secret.sub(lambda m: m.group(1) + "[скрыто]", value)


def _visible(text, role):
    if not isinstance(text, str):
        return ""
    text = text.strip()
    if role == "user":
        # These wrappers are inserted by Codex or its host, including in some
        # older response_item.user records. Preserve any following genuine text.
        if text.startswith("# AGENTS.md instructions for ") or text.startswith("<subagent_notification"):
            return ""
        text = _context_block.sub("", text).strip()
        reply = re.fullmatch(r"<send_user_message_question_reply[^>]*>([\s\S]*)</send_user_message_question_reply>", text)
        if reply:
            try:
                answers = json.loads(reply.group(1))
                text = "\n".join(f"{x.get('question', '')}\n{x['answer']}" for x in answers
                                 if isinstance(x, dict) and isinstance(x.get("answer"), str) and x["answer"])
            except (ValueError, TypeError):
                return ""
    else:
        text = re.sub(r"<oai-mem-citation>[\s\S]*?(?:</oai-mem-citation>|\Z)", "", text).strip()
    return _redact(text).strip()


def _blocks(value):
    if isinstance(value, str):
        return value
    if not isinstance(value, list):
        return ""
    return "\n".join(b["text"] for b in value if isinstance(b, dict) and
                     b.get("type", "").lower() in ("text", "input_text", "output_text") and
                     isinstance(b.get("text"), str))


def _visible_item(item):
    kind = item.get("type", "").lower()
    if kind == "usermessage":
        return "user", _visible(_blocks(item.get("content")), "user")
    if kind == "agentmessage" and item.get("phase") in (None, "final_answer") and not item.get("recipient"):
        return "assistant", _visible(item.get("text") or _blocks(item.get("content")), "assistant")
    return None, ""


def _normal_session(meta):
    if meta.get("agent_path") or meta.get("agent_role") or meta.get("agent_nickname"):
        return False
    if isinstance(meta.get("source"), dict) or meta.get("parent_thread_id"):
        return False
    if str(meta.get("thread_source") or "").lower() in ("subagent", "agent", "internal", "memory", "automation"):
        return False
    src = str(meta.get("source") or "").lower()
    return not ("subagent" in src or src.startswith("{") or src in ("internal", "memory"))


def _open_ro(path):
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    return db


def _latest_sqlite(directory, prefix):
    candidates = [(int(m.group(1)), p) for p in directory.glob(prefix + "_*.sqlite")
                  if (m := re.fullmatch(re.escape(prefix) + r"_(\d+)\.sqlite", p.name))]
    return max(candidates)[1] if candidates else None


def _checkpoint(db, key):
    row = db.execute("SELECT * FROM checkpoints WHERE key=?", (key,)).fetchone()
    return dict(row) if row else {}


def _save(db, key, chat, cursor, size=0, mtime=0):
    db.execute("INSERT OR REPLACE INTO checkpoints(key,chat_id,cursor,size,mtime) VALUES(?,?,?,?,?)",
               (key, chat, cursor, size, mtime))


def _from_history(history, meta, report, stamp):
    raw_id = str(meta["id"])
    chat_id = "codex:" + raw_id
    key = "history:" + raw_id
    # Use one snapshot for the watermark and contents. Updated ordinals also
    # capture edits to an earlier item in a running turn.
    history.execute("BEGIN")
    try:
        end = history.execute("SELECT max(updated_at_ordinal) FROM thread_items WHERE thread_id=?",
                              (raw_id,)).fetchone()[0]
        if end is None:
            return False
        with _db(True) as db:
            cp = _checkpoint(db, key)
            cursor = cp.get("cursor", -1)
            if cursor > end:
                cursor = -1
            first = cursor < 0
            if first:
                db.execute("DELETE FROM messages WHERE chat_id=?", (chat_id,))
                db.execute("DELETE FROM checkpoints WHERE chat_id=?", (chat_id,))
            title = _redact(str(meta.get("title") or meta.get("name") or "Чат Codex"))
            updated = _utc(meta.get("updated_at_ms") or meta.get("updated_at") or stamp / 10**9)
            _put_chat(db, chat_id, title, "codex", updated)
            if end == cursor:
                return True
            sql = """SELECT item_id,item_json,rollout_ordinal,created_at_ms FROM thread_items
                     WHERE thread_id=? AND updated_at_ordinal>? AND item_type IN ('userMessage','agentMessage')
                       AND (item_type='userMessage' OR coalesce(json_extract(item_json,'$.phase'),'final_answer')='final_answer')
                     ORDER BY rollout_ordinal,item_id"""
            for row in history.execute(sql, (raw_id, cursor)):
                item = json.loads(row["item_json"])
                role, body = _visible_item(item)
                if body:
                    _put_message(db, chat_id, title, str(row["item_id"]), row["rollout_ordinal"],
                                 role, body, _utc(row["created_at_ms"] or updated))
                    report["messages_processed"] += 1
            _save(db, key, chat_id, end, mtime=stamp)
        return True
    finally:
        history.rollback()


def _raw_item(record):
    """Return (priority, role, text) only for explicitly visible message types."""
    kind = record.get("type")
    p = record.get("payload") or {}
    sub = p.get("type")
    if kind == "event_msg":
        if sub == "item_completed":
            role, body = _visible_item(p.get("item") or {})
            return 3, role, body
        if sub == "user_message":
            return 2, "user", _visible(p.get("message"), "user")
        if sub == "agent_message" and p.get("phase") in (None, "final_answer"):
            return 1, "assistant", _visible(p.get("message"), "assistant")
    if kind == "response_item" and sub == "message":
        role = p.get("role")
        if role not in ("user", "assistant") or p.get("recipient") not in (None, "all"):
            return 0, None, ""
        if role == "assistant" and (p.get("phase") not in (None, "final_answer")
                                    or p.get("channel") not in (None, "final")):
            return 0, None, ""
        return (2 if role == "assistant" else 1), role, _visible(_blocks(p.get("content")), role)
    return 0, None, ""


def _raw_open(path):
    if path.suffix == ".zst":
        return zstd.open(path, "rb")
    return path.open("rb")


def _raw_file(path, meta_by_id, titles, covered, report):
    sf = path.stat()
    key = "file:" + str(path.resolve())
    with _db() as db:
        old = _checkpoint(db, key)
    if old and old["mtime"] == sf.st_mtime_ns and old["size"] == sf.st_size:
        if old["chat_id"]:
            covered.add(old["chat_id"].removeprefix("codex:"))
        return
    with _raw_open(path) as stream:
        header = json.loads(stream.readline())
        if header.get("type") != "session_meta":
            report["unusable_files"] += 1
            return
        meta = header.get("payload", {})
        ident = str(meta.get("id") or meta.get("session_id") or "")
        if not ident or ident in covered or not _normal_session(meta):
            return
        chat_id = "codex:" + ident
        meta_db = meta_by_id.get(ident, {})
        if meta_db and not _normal_session(meta_db):
            return
        title = _redact(str(meta_db.get("title") or titles.get(ident) or "Чат Codex"))
        updated = _utc(meta_db.get("updated_at_ms") or sf.st_mtime)
        # Replay only the last open turn on plaintext append, since a higher
        # fidelity event for the same message may arrive later in that turn.
        start = stream.tell()
        incremental = old and old["chat_id"] == chat_id and path.suffix != ".zst" and old["size"] < sf.st_size
        if incremental:
            start = max(start, old["cursor"])
            stream.seek(start)
        checkpoint = start
        selected = []
        turn = []
        def flush():
            priorities = {}
            for priority, role, _, _, _ in turn:
                priorities[role] = max(priority, priorities.get(role, 0))
            selected.extend(row for row in turn if row[0] == priorities[row[1]])
            turn.clear()

        while True:
            offset = stream.tell()
            line = stream.readline()
            if not line:
                break
            try:
                record = json.loads(line)
            except (ValueError, UnicodeError):
                if line.endswith(b"\n"):
                    report["malformed_records"] += 1
                continue
            payload = record.get("payload") or {}
            if record.get("type") == "event_msg" and payload.get("type") == "task_started":
                flush()
                checkpoint = offset
            priority, role, body = _raw_item(record)
            if body:
                turn.append((priority, role, body, _utc(record.get("timestamp") or updated), offset))
            if record.get("type") == "event_msg" and payload.get("type") in ("task_complete", "turn_aborted"):
                flush()
                checkpoint = stream.tell()
        flush()
    with _db(True) as db:
        if _checkpoint(db, key) != old:
            return
        _put_chat(db, chat_id, title, "codex", updated)
        if incremental:
            db.execute("DELETE FROM messages WHERE chat_id=? AND position>=?", (chat_id, start))
        else:
            db.execute("DELETE FROM messages WHERE chat_id=?", (chat_id,))
        db.execute("DELETE FROM checkpoints WHERE key=?", ("history:" + ident,))
        for _, role, body, created, offset in selected:
            _put_message(db, chat_id, title, "raw:" + str(offset), offset, role, body, created)
        _save(db, key, chat_id, checkpoint, sf.st_size, sf.st_mtime_ns)
        report["messages_processed"] += len(selected)
    covered.add(ident)
    report["raw_chats"] += 1


def sync_codex(codex_home=None):
    """Import local root conversations, including archived ones; returns only counters.

    Prefer the paginated item history, using per-thread mutation ordinals. Legacy,
    unprojected or metadata-orphaned rollouts are read from JSONL/Zstandard.
    """
    root = Path(codex_home or os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    report = dict(history_chats=0, raw_chats=0, chats_seen=0, messages_processed=0,
                  unavailable_chats=0, unusable_files=0, malformed_records=0, errors=0)
    covered = set()
    meta_by_id = {}
    titles = {}
    if not root.is_dir():
        report["errors"] = 1
        return report
    with _sync_lock, contextlib.ExitStack() as stack:
        try:
            state_file = _latest_sqlite(root, "state")
            if state_file:
                state = stack.enter_context(contextlib.closing(_open_ro(state_file)))
                # Only read metadata needed to identify source chats.
                cols = {row[1] for row in state.execute("PRAGMA table_info(threads)")}
                wanted = ("id","title","source","agent_path","agent_role","agent_nickname","thread_source",
                          "updated_at_ms","updated_at","name","rollout_path")
                for row in state.execute("SELECT " + ",".join(c for c in wanted if c in cols) + " FROM threads"):
                    meta_by_id[str(row["id"])] = dict(row)
        except (sqlite3.Error, OSError):
            report["errors"] += 1
        try:
            index = root / "session_index.jsonl"
            if index.is_file():
                with index.open("rb") as f:
                    for line in f:
                        try:
                            row = json.loads(line)
                            if row.get("thread_name"):
                                titles[str(row["id"])] = row["thread_name"]
                        except (KeyError, ValueError, TypeError):
                            report["malformed_records"] += 1
        except OSError:
            report["errors"] += 1
        try:
            hist_file = _latest_sqlite(root, "thread_history")
            if hist_file:
                hist = stack.enter_context(contextlib.closing(_open_ro(hist_file)))
                stamp = hist_file.stat().st_mtime_ns
                for ident, meta in meta_by_id.items():
                    if _normal_session(meta):
                        if not meta.get("title"):
                            meta["title"] = titles.get(ident)
                        if _from_history(hist, meta, report, stamp):
                            covered.add(ident)
                            report["history_chats"] += 1
        except (ValueError, sqlite3.Error, OSError):
            report["errors"] += 1
        excluded = {k for k, v in meta_by_id.items() if not _normal_session(v)}
        try:
            paths = set()
            for directory in (root / "sessions", root / "archived_sessions"):
                # Paths need not be present for cloud-native/history-only threads.
                paths.update(directory.rglob("*.jsonl"))
                paths.update(directory.rglob("*.jsonl.zst"))
            for meta in meta_by_id.values():
                raw = meta.get("rollout_path")
                if raw and str(meta["id"]) not in covered | excluded:
                    path = Path(raw)
                    if path.is_absolute() and path.is_relative_to(root) and path.is_file():
                        paths.add(path)
            for path in sorted(paths, key=lambda p: (p.suffix == ".zst", str(p))):
                name = re.search(r"([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})\.jsonl(?:\.zst)?$", path.name)
                if name and name.group(1) in covered | excluded:
                    continue
                try:
                    _raw_file(path, meta_by_id, titles, covered, report)
                except (ValueError, OSError, EOFError, sqlite3.Error, zstd.ZstdError):
                    report["unusable_files"] += 1
        except OSError:
            report["errors"] += 1
    report["chats_seen"] = len(covered)
    report["unavailable_chats"] = len(set(meta_by_id) - excluded - covered)
    return report


def sync_chatgpt(import_dir=None):
    """Import complete local conversation snapshots; validate before replacing a chat."""
    directory = Path(import_dir) if import_dir is not None else _path.parent / "imports" / "chatgpt"
    report = dict(files_seen=0, chats_imported=0, unchanged=0, errors=0, messages_processed=0)
    with _sync_lock:
        for path in sorted(directory.glob("*.json")):
            report["files_seen"] += 1
            key = "chatgpt-file:" + str(path.resolve())
            try:
                sf = path.stat()
                with _db() as db:
                    old = _checkpoint(db, key)
                if old and old["size"] == sf.st_size and old["mtime"] == sf.st_mtime_ns:
                    report["unchanged"] += 1
                    continue
                data = json.loads(path.read_text(encoding="utf-8-sig"))
                if (not isinstance(data, dict) or not isinstance(data.get("id"), str) or not data["id"].strip()
                    or data.get("source", "chatgpt") != "chatgpt" or not isinstance(data.get("messages"), list)):
                    raise ValueError("Invalid snapshot.")
                chat_id = "chatgpt:" + data["id"]
                title = _redact(str(data.get("title") or "Чат ChatGPT"))
                updated = _utc(data.get("updated") or sf.st_mtime)
                visible = []
                for item in data["messages"]:
                    if not isinstance(item, dict):
                        raise ValueError("Invalid message.")
                    role = item.get("role")
                    if role not in ("user", "assistant"):
                        continue
                    if not isinstance(item.get("content"), str):
                        raise ValueError("Invalid message body.")
                    body = _visible(item["content"], role)
                    if body:
                        visible.append((role, body, _utc(item.get("created") or updated)))
                with _db(True) as db:
                    if _checkpoint(db, key) != old:
                        continue
                    _put_chat(db, chat_id, title, "chatgpt", updated)
                    for pos, (role, body, created) in enumerate(visible):
                        _put_message(db, chat_id, title, str(pos), pos, role, body, created)
                    db.execute("DELETE FROM messages WHERE chat_id=? AND position>=?", (chat_id, len(visible)))
                    _save(db, key, chat_id, len(visible), sf.st_size, sf.st_mtime_ns)
                report["chats_imported"] += 1
                report["messages_processed"] += len(visible)
            except (ValueError, OSError, sqlite3.Error, OverflowError):
                report["errors"] += 1
    return report
