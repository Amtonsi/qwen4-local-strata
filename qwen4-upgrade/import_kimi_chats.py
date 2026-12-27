"""Import complete main Kimi conversations from local session journals."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent / "strata" / "4gbVramStrata-v0.2.0-windows-x64"))
from serve import library

SESSIONS = (Path.home() / "AppData/Roaming/kimi-desktop/daimon-share/daimon/runtime/kimi-code/home/sessions")
# Optional local allow-list. Never commit real conversation identifiers.
ALLOW = Path(__file__).with_name("kimi-titles.local.json")
TITLES = json.loads(ALLOW.read_text(encoding="utf-8-sig")) if ALLOW.is_file() else {}
REPORT = (Path(__file__).resolve().parents[1] / "qwen4-upgrade/kimi-chat-import-report.json")


def text_of(message):
    parts = message.get("content") or []
    if isinstance(parts, str):
        return parts
    return "\n".join(part.get("text", "") for part in parts if isinstance(part, dict) and part.get("type") == "text")


def read_messages(path):
    messages = []
    seen = set()
    with path.open(encoding="utf-8") as source:
        for line in source:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            kind = record.get("type")
            if kind == "context.clear":
                messages.clear()
                seen.clear()
                continue
            if kind == "context.undo":
                count = record.get("count", 0)
                if count:
                    removed = messages[-count:] if count < len(messages) else messages[:]
                    for message in removed:
                        seen.discard(message.get("id"))
                    messages = messages[:-count] if count < len(messages) else []
                continue
            if kind != "context.append_message":
                continue
            message = record.get("message") or {}
            role = message.get("role")
            if role not in ("user", "assistant"):
                continue
            if role == "user" and (message.get("origin") or {}).get("kind", "user") != "user":
                continue
            text = text_of(message).strip()
            if not text or text.startswith(("<system-reminder", "<notification")):
                continue
            ident = message.get("id") or f"{record.get('time')}:{len(messages)}"
            if ident in seen:
                continue
            seen.add(ident)
            messages.append({"role": role, "content": text, "created": record.get("time"), "id": ident})
    return messages


def iso(milliseconds):
    return datetime.fromtimestamp(milliseconds / 1000, timezone.utc).isoformat() if milliseconds else ""


def main():
    target = library.shared()
    results = []
    for state_path in SESSIONS.glob("wd_*/conv-*/state.json"):
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        custom = state.get("custom") or {}
        key = custom.get("conversationKey")
        if key not in TITLES:
            continue
        wire = state_path.parent / "agents" / "main" / "wire.jsonl"
        if not wire.is_file():
            continue
        messages = read_messages(wire)
        if not messages:
            continue
        ident = key.rsplit(":", 1)[-1]
        updated = max((m["created"] for m in messages if m["created"]), default=0)
        target.save_chat({
            "id": "kimi:" + ident,
            "title": "[Kimi] " + TITLES[key],
            "source": "kimi",
            "updated": iso(updated),
            "messages": messages,
        })
        results.append({"id": ident, "title": TITLES[key], "messages": len(messages)})
    result = {"conversations": results, "imported_chats": len(results),
              "imported_messages": sum(item["messages"] for item in results),
              "library_stats": target.stats(), "imported_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    REPORT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
