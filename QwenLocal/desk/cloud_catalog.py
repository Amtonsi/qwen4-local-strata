"""Offline index of ChatGPT titles and source-provided descriptions pending full import."""
import json
import os
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

import memory_store as mem

ROOT = Path(os.environ.get("QWEN_LOCAL_DATA") or Path(__file__).resolve().parents[1]/"data")
CATALOG = ROOT/"imports/chatgpt/.catalog"
UUID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")

@lru_cache(maxsize=1)
def _load(mtime):
    docs={}
    for raw in json.loads(CATALOG.read_text(encoding="utf8")):
        ident=raw.get("id","")
        if not UUID.fullmatch(ident): continue
        key="chatgpt:"+ident
        docs[key]={"id":key,"source":"chatgpt","title":mem._redact(str(raw.get("title") or "ChatGPT")),
                   "updated":str(raw.get("updated","")), "pending":True,
                   "summary":mem._redact(str(raw.get("summary") or ""))[:2000],
                   "url":"https://chatgpt.com/c/"+quote(ident)}
    return docs

def cards():
    try: return _load(CATALOG.stat().st_mtime_ns)
    except (OSError,ValueError): return {}

def hit(card):
    text="Карточка каталога ChatGPT. Полный текст пока не загружен. Название: "+card["title"]
    if card["summary"]: text+=". Краткое описание источника: "+card["summary"]
    return {"title":card["title"],"chat_id":card["id"],"text":text,"source":"chatgpt",
            "created":card["updated"],"message_id":"catalog:"+card["id"],"pending":True}

def search(query, limit, loaded):
    terms={w[:6] for w in re.findall(r"[^\W_]+",query.casefold()) if len(w)>1 and w not in mem._stop_words}
    if not terms: return []
    ranked=[]
    for cid,card in cards().items():
        if cid in loaded: continue
        title=card["title"].casefold()
        desc=card["summary"].casefold()
        hits=sum(3 if w in title else 1 if w in desc else 0 for w in terms)
        if hits: ranked.append((hits,card["updated"],cid,card))
    return [hit(card) for _,_,_,card in sorted(ranked,reverse=True)[:limit]]
