"""Task-based selection from the complete imported Kimi skill catalogue."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "kimi_skills"


@lru_cache(maxsize=1)
def entries():
    manifest = ROOT / "manifest.json"
    if not manifest.is_file():
        return []
    return json.loads(manifest.read_text(encoding="utf-8"))["skills"]


def select(question):
    query = str(question).casefold()
    best = None
    for item in entries():
        ident = item["id"].casefold()
        short = ident.split("__", 1)[-1]
        score = 0
        if ident in query or short in query:
            score += 100
        for part in short.split("-"):
            if len(part) >= 3 and part in query:
                score += 6
        for keyword in item["keywords"]:
            word = keyword.casefold()
            if len(word) >= 3 and word in query:
                score += 2
        if score >= 6 and (best is None or score > best[0]):
            best = (score, item)
    return best[1] if best else None


def instructions(item):
    text = (ROOT / item["instructions_file"]).read_text(encoding="utf-8")
    return (f"Навык Kimi: {item['title']}\n{item['description']}\n\n"
            + text[:6500]
            + ("\n\n" + item["fallback"] if item.get("plugin_required") else ""))
