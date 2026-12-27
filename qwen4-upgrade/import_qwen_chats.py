"""Import all current and archived QwenLocal conversations into Strata."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sqlite3
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent / "strata" / "4gbVramStrata-v0.2.0-windows-x64"))
from serve import library

QWEN = (Path(__file__).resolve().parents[1] / "QwenLocal/data")
STRATA_DATA = (Path(__file__).resolve().parents[1] / "qwen4-upgrade/strata-data")
REPORT = (Path(__file__).resolve().parents[1] / "qwen4-upgrade/chat-import-report.json")


def main():
    target = library.shared()
    if target.path.exists():
        backup = STRATA_DATA / f"library-before-import-{time.strftime('%Y%m%d-%H%M%S')}.sqlite3"
        shutil.copy2(target.path, backup)
    with sqlite3.connect(f"file:{(QWEN / 'memory.sqlite3').as_posix()}?mode=ro", uri=True) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        chats = db.execute("SELECT id,title,source,updated FROM chats").fetchall()
        rows = db.execute("SELECT id,chat_id,origin,position,role,content,created FROM messages "
                          "ORDER BY chat_id,position,id").fetchall()
    extras = {}
    with sqlite3.connect(f"file:{(QWEN / 'desk.sqlite3').as_posix()}?mode=ro", uri=True) as db:
        for message_id, raw in db.execute("SELECT message,json FROM extras"):
            try:
                extras[message_id] = json.loads(raw)
            except ValueError:
                pass
    grouped = {chat[0]: {"chat": chat, "messages": []} for chat in chats}
    for row in rows:
        message_id, chat_id, origin, position, role, content, created = row
        if chat_id not in grouped or role not in ("user", "assistant"):
            continue
        message = {"role": role, "content": content, "created": created, "origin": origin, "position": position}
        extra = extras.get(message_id) or {}
        for key in ("attachments", "media", "sources", "web_sources"):
            if key in extra:
                message[key] = extra[key]
        grouped[chat_id]["messages"].append(message)
    imported = 0
    for chat_id, title, source, updated in chats:
        messages = grouped[chat_id]["messages"]
        shown = title if source == "qwen" else f"[{source}] {title}"
        target.save_chat({"id": chat_id, "title": shown, "source": source,
                          "updated": updated, "messages": messages})
        imported += 1
    stats = target.stats()
    expected_messages = sum(len(item["messages"]) for item in grouped.values())
    assert stats["chats"] >= imported
    assert stats["messages"] >= expected_messages
    result = {"imported_chats": imported, "imported_messages": expected_messages,
              "library_stats": stats, "source_integrity": "ok", "imported_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    REPORT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
