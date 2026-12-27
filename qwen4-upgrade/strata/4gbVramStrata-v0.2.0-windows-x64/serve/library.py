"""Server-side chat library for Strata, stored only on the local F: drive."""
from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
import re
import sqlite3
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT.parent / "strata-data" / "library.sqlite3"
_lock = threading.RLock()
_shared = None


class Library:
    def __init__(self, path=DB_PATH):
        self.background = None
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute("CREATE TABLE IF NOT EXISTS chats ("
                       "id TEXT PRIMARY KEY, title TEXT NOT NULL, source TEXT NOT NULL, "
                       "updated TEXT NOT NULL, messages TEXT NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS chats_updated ON chats(updated DESC)")

            db.execute("CREATE TABLE IF NOT EXISTS context_notes ("
                       "chat_id TEXT PRIMARY KEY, covered INTEGER NOT NULL, digest TEXT NOT NULL, "
                       "note TEXT NOT NULL, method TEXT NOT NULL)")

    def get_chat(self,chat_id):
        with self.connection() as db:
            row=db.execute("SELECT * FROM chats WHERE id=?",(chat_id,)).fetchone()
        return dict(row,messages=json.loads(row["messages"])) if row else None

    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    @contextmanager
    def connection(self):
        db = self.connect()
        try:
            with db:
                yield db
        finally:
            db.close()

    def close(self):
        pass

    @staticmethod
    def validate(chat):
        if not isinstance(chat, dict) or not isinstance(chat.get("id"), str) or not chat["id"].strip():
            raise ValueError("У чата должен быть строковый id")
        messages = chat.get("messages")
        if not isinstance(messages, list):
            raise ValueError("У чата должен быть список сообщений")
        clean = []
        for message in messages:
            if not isinstance(message, dict) or message.get("role") not in ("user", "assistant"):
                continue
            if not isinstance(message.get("content"), str):
                continue
            clean.append(message)
        return {
            "id": chat["id"],
            "title": str(chat.get("title") or "Новый чат")[:160],
            "source": str(chat.get("source") or "qwen"),
            "updated": str(chat.get("updated") or time.strftime("%Y-%m-%dT%H:%M:%S")),
            "messages": clean,
        }

    def save_chat(self, chat):
        clean = self.validate(chat)
        with _lock, self.connection() as db:
            db.execute("INSERT INTO chats(id,title,source,updated,messages) VALUES(?,?,?,?,?) "
                       "ON CONFLICT(id) DO UPDATE SET title=excluded.title,source=excluded.source,"
                       "updated=excluded.updated,messages=excluded.messages",
                       (clean["id"], clean["title"], clean["source"], clean["updated"],
                        json.dumps(clean["messages"], ensure_ascii=False)))
            if not clean["messages"]:
                db.execute("DELETE FROM context_notes WHERE chat_id=?", (clean["id"],))
        if self.background is not None:
            rows = clean["messages"]
            if not rows:
                self.background.forget(clean["id"])
                if getattr(self,"prefill",None):
                    self.prefill.cancel(clean["id"])
            elif rows[-1].get("state") != "streaming" and (
                    len(rows) >= 12 or sum(len(m["content"]) for m in rows) >= 3600):
                self.background.submit(clean["id"])
        return clean

    def delete_chat(self, chat_id):
        with _lock, self.connection() as db:
            db.execute("DELETE FROM context_notes WHERE chat_id=?", (chat_id,))
            db.execute("DELETE FROM chats WHERE id=?", (chat_id,))

        if self.background is not None:
            self.background.forget(chat_id)
            if getattr(self,"prefill",None):
                self.prefill.cancel(chat_id)

    def list_chats(self):
        with self.connection() as db:
            rows = db.execute("SELECT * FROM chats ORDER BY updated DESC, id").fetchall()
        return [dict(row, messages=json.loads(row["messages"])) for row in rows]

    def stats(self):
        chats = self.list_chats()
        sources = {}
        for chat in chats:
            sources[chat["source"]] = sources.get(chat["source"], 0) + 1
        return {"chats": len(chats), "messages": sum(len(chat["messages"]) for chat in chats), "sources": sources}

    def search(self, query, limit=5):
        terms = [word.casefold() for word in re.findall(r"[\w-]{3,}", query.casefold(), re.UNICODE)]
        terms = list(dict.fromkeys(terms))[:8]
        if not terms:
            return []
        ranked = []
        for chat in self.list_chats():
            for message in chat["messages"]:
                text = message["content"].strip()
                folded = text.casefold()
                score = sum(folded.count(term) for term in terms)
                if not score:
                    continue
                pos = min((folded.find(term) for term in terms if folded.find(term) >= 0), default=0)
                start = max(0, pos - 180)
                ranked.append((score, chat["updated"], {
                    "chat_id": chat["id"], "title": chat["title"], "source": chat["source"],
                    "updated": chat["updated"], "role": message["role"], "text": text[start:start + 1200],
                }))
        ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
        return [row for _, _, row in ranked[:max(1, min(int(limit), 20))]]


def shared():
    global _shared
    if _shared is None:
        _shared = Library()
    return _shared


def handle_get(handler):
    if not handler._authorized():
        return True
    path = handler.path.split("?")[0].rstrip("/")
    if path == "/api/library":
        handler._json(200, {"chats": shared().list_chats(), "stats": shared().stats()})
        return True
    if path == "/api/skills":
        from serve import russian
        handler._json(200, {"skills": russian.skill_entries()})
        return True
    return False


def handle_post(handler):
    path = handler.path.split("?")[0].rstrip("/")
    if path not in ("/api/library/chat", "/api/library/delete", "/api/library/read"):
        return False
    if not handler._own_page("the local chat library can be changed"):
        return True
    try:
        body = json.loads(handler._body() or b"{}")
        if path.endswith("/read"):
            handler._json(200, {"chat":shared().get_chat(str(body.get("id") or ""))})
        elif path.endswith("/delete"):
            shared().delete_chat(str(body.get("id") or ""))
            handler._json(200, {"ok": True})
        else:
            chat = shared().save_chat(body.get("chat") or body)
            handler._json(200, {"ok": True, "chat": chat})
    except (ValueError, TypeError, sqlite3.Error) as error:
        handler._json(400, {"error": {"message": str(error)}})
    return True
