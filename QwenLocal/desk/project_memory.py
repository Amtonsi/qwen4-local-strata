"""Project assignments and source-backed memories in the existing conversation archive."""
import hashlib
import json
import re
import unicodedata

import memory_store as mem


SCHEMA = """
CREATE TABLE IF NOT EXISTS pm_projects(code TEXT PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pm_bindings(chat TEXT PRIMARY KEY REFERENCES chats(id) ON DELETE CASCADE,
    project TEXT NOT NULL REFERENCES pm_projects(code));
CREATE TABLE IF NOT EXISTS pm_facts(
    id INTEGER PRIMARY KEY, owner TEXT NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL,
    body TEXT NOT NULL, chat TEXT NOT NULL, origin TEXT NOT NULL, stamp TEXT NOT NULL,
    digest TEXT NOT NULL, live INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS pm_fact_origin ON pm_facts(chat,origin);
CREATE TABLE IF NOT EXISTS pm_changes(fact INTEGER NOT NULL, body TEXT NOT NULL, chat TEXT NOT NULL,
    origin TEXT NOT NULL, stamp TEXT NOT NULL, reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pm_hidden(chat TEXT NOT NULL, origin TEXT NOT NULL, owner TEXT NOT NULL,
    phrase TEXT NOT NULL, PRIMARY KEY(chat,origin,owner,phrase));
CREATE TABLE IF NOT EXISTS pm_links(answer_chat TEXT, answer_origin TEXT, source_chat TEXT, source_origin TEXT,
    PRIMARY KEY(answer_chat,answer_origin,source_chat,source_origin));
CREATE INDEX IF NOT EXISTS pm_link_sources ON pm_links(source_chat,source_origin);
CREATE TABLE IF NOT EXISTS pm_queue(mid INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS pm_control(chat TEXT, origin TEXT, result TEXT, PRIMARY KEY(chat,origin));
CREATE TABLE IF NOT EXISTS pm_state(name TEXT PRIMARY KEY);
CREATE TRIGGER IF NOT EXISTS pm_new AFTER INSERT ON messages WHEN NEW.role='user' BEGIN
    INSERT OR IGNORE INTO pm_queue VALUES(NEW.id);
END;
CREATE TRIGGER IF NOT EXISTS pm_edit AFTER UPDATE OF content,role ON messages
WHEN NEW.content<>OLD.content OR NEW.role<>OLD.role BEGIN
    INSERT OR IGNORE INTO pm_queue VALUES(NEW.id);
    DELETE FROM pm_control WHERE chat=NEW.chat_id AND origin=NEW.origin;
END;
"""


def initialize():
    with mem._db() as db:
        db.executescript(SCHEMA)
        if db.execute("INSERT OR IGNORE INTO pm_state VALUES('initial-queue-v1')").rowcount:
            db.execute("INSERT OR IGNORE INTO pm_queue SELECT id FROM messages WHERE role='user'")


def _norm(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", str(text)).casefold().replace("ё", "е")))


def _digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _has(text, phrase):
    return bool(phrase) and " "+phrase+" " in " "+text+" "


def validate_project_name(name):
    if not isinstance(name, str) or len(name.strip()) > 100 or any(ord(c) < 32 for c in name):
        raise ValueError("Название проекта должно занимать одну строку длиной до 100 символов.")
    name = name.strip()
    if name and not _norm(name):
        raise ValueError("В названии проекта нужны буквы или цифры.")
    return name


def _set_project(db, chat, name):
    name = validate_project_name(name)
    if not db.execute("SELECT 1 FROM chats WHERE id=?", (chat,)).fetchone():
        raise ValueError("Чат не найден.")
    if not name:
        db.execute("DELETE FROM pm_bindings WHERE chat=?", (chat,))
        return ""
    code = _norm(name)
    db.execute("INSERT OR IGNORE INTO pm_projects VALUES(?,?)", (code,name))
    db.execute("INSERT INTO pm_bindings VALUES(?,?) ON CONFLICT(chat) DO UPDATE SET project=excluded.project",
               (chat,code))
    return db.execute("SELECT name FROM pm_projects WHERE code=?", (code,)).fetchone()[0]


def set_project(chat_id, name):
    with mem._db(True) as db:
        return _set_project(db, chat_id, name)


def project_for(chat_id):
    with mem._db() as db:
        row = db.execute("SELECT name FROM pm_projects JOIN pm_bindings ON code=project WHERE chat=?", (chat_id,)).fetchone()
        return row[0] if row else ""


def list_projects():
    with mem._db() as db:
        return [r[0] for r in db.execute("SELECT name FROM pm_projects ORDER BY code")]


class Scope:
    def __init__(self, db, chat, query="", linked=None):
        self.chat, self.linked = chat, linked
        self.bindings = dict(db.execute("SELECT chat,project FROM pm_bindings"))
        self.projects = dict(db.execute("SELECT code,name FROM pm_projects"))
        self.titles = dict(db.execute("SELECT id,title FROM chats"))
        self.code = self.for_chat(chat) or self.for_chat(linked) or self.in_text(query)

    def in_text(self, text):
        text = _norm(text)
        matches = [p for p in self.projects if _has(text,p)]
        return matches[0] if len(matches)==1 else ""

    def for_chat(self, chat):
        return self.bindings.get(chat) or self.in_text(self.titles.get(chat,""))

    def accepts(self, chat, text=""):
        if chat and chat==self.chat:
            return True
        source_code = self.for_chat(chat)
        if chat and chat==self.linked and (not source_code or self.code==source_code):
            return True
        if self.code:
            return (source_code or self.in_text(text)) == self.code
        return not source_code


def project_chats(chat_id, query, linked=None):
    with mem._db() as db:
        scope=Scope(db,chat_id,query,linked)
        if not scope.code:
            return []
        return [cid for cid in scope.titles if cid==chat_id or scope.for_chat(cid)==scope.code or
                (cid==linked and scope.accepts(cid))]


_source_sql = """SELECT m.id AS message_id,m.chat_id,m.origin,m.role,m.content,m.created,c.title,c.source
    FROM messages m JOIN chats c ON c.id=m.chat_id """
_fact_sql = """SELECT f.*,m.id AS message_id,m.content,c.title,c.source FROM pm_facts f
    JOIN messages m ON f.chat=m.chat_id AND f.origin=m.origin JOIN chats c ON c.id=f.chat WHERE f.live=1 """
_auto = re.compile(r"^(?:мы\s+)?(?:(?P<pref>(?:я\s+)?предпочитаю|мне удобнее|мое предпочтение|для меня важно)|"
                   r"(?P<decision>решили|договорились|решено|(?:я )?выбираю|я выбрал[аи]?|выбрали|решение|"
                   r"остановились на|останавливаемся на|будем использовать|оставляем)|"
                   r"(?P<state>проверено|проверили|(?:я )?проверил[аи]?|статус проекта|текущее состояние)|"
                   r"(?P<next>следующий шаг|дальше планируем|следующая задача))\b\s*[:—-]?\s*",
                   re.I)
_remember = re.compile(r"^(?:запомни(?:,?\s+что)?|remember)\b\s*[:,—-]?\s*",re.I)
_commands = re.compile(r"^(?:(?P<project>проект|project)\s*:\s*|(?P<forget>забудь|forget)\b\s*[:]?\s*|"
                       r"(?P<correct>исправь|correct)\b\s*[:]?\s*|(?P<list>что (?:ты )?помнишь|покажи (?:память|факты проекта)|список воспоминаний)\s*[?!.]?\s*$)",re.I)
_labels = {"pref":"Предпочтение","decision":"Решение","state":"Состояние","next":"Следующий шаг","fact":"Факт"}
_stop = set("в на и а мы я ты он по за до от этом какая что как меня мое моем какой где помнишь помни мне проект проекта продолжи настройку нужно про для это".split())


def _body(row):
    return ((row["label"]+" = ") if row["label"] else "")+row["body"]


def _candidate(text):
    if len(text)>3600 or "```" in text:
        return None
    if "\n" in text:
        # A marked sentence inside a short status update is evidence; pasted logs
        # and ambiguous multi-fact updates remain searchable in the original.
        lines=[line.strip(" \t*-") for line in text.splitlines() if line.strip()]
        if _remember.match(lines[0]) and not lines[0][_remember.match(lines[0]).end():].strip():
            lines=["Запомни: "+line for line in lines[1:]]
        marked=[line for line in lines if _remember.match(line) or _auto.match(line.replace("ё","е"))]
        if len(marked)!=1:
            return None
        text=marked[0]
    remember = _remember.match(text)
    if remember:
        text = text[remember.end():].strip()
    elif not _auto.match(text.replace("ё","е")) or "?" in text:
        return None
    marker = _auto.match(text.replace("ё","е"))
    kind = marker.lastgroup if marker else "fact"
    body = text[marker.end():].strip(" :,.") if marker else text
    label = ""
    split = re.match(r"^([^=\n]{1,85}?)\s+=\s*(.+)$",body)
    if split:
        label, body = split[1].strip(), split[2].strip()
    if body and _norm(body) and len(body)<=1100:
        return kind,label,body
    return None


def _hit(row, scope):
    return dict(chat_id=row["chat"],message_id=row["message_id"],origin=row["origin"],source=row["source"],
                title=row["title"],created=row["stamp"],text=_body(row),fact_id=row["id"],kind=_labels[row["kind"]],
                project=scope.projects.get(scope.for_chat(row["owner"]) or scope.in_text(_body(row)),""))


def _tokens(text):
    return {w[:6] for w in _norm(text).split() if len(w)>1 and w not in _stop}


def _available(db, scope):
    for row in db.execute(_fact_sql+"ORDER BY f.stamp DESC,f.id DESC"):
        if row["digest"] != _digest(row["content"]):
            continue
        project = scope.for_chat(row["owner"]) or scope.in_text(_body(row))
        if row["owner"]==scope.chat or scope.accepts(row["owner"],_body(row)) and (project or row["owner"]==scope.linked):
            yield row
        elif not project and (not scope.code or row["kind"]=="pref"):
            yield row


def _save(db, msg, kind, label, body, owner, previous=None):
    if previous is not None:
        _retire(db,previous,"исправлено")
        fid=previous["id"]
        db.execute("""UPDATE pm_facts SET kind=?,label=?,body=?,chat=?,origin=?,stamp=?,digest=?,live=1 WHERE id=?""",
                   (kind,label,body,msg["chat_id"],msg["origin"],msg["created"],_digest(msg["content"]),fid))
        return fid
    return db.execute("""INSERT INTO pm_facts(owner,kind,label,body,chat,origin,stamp,digest)
        VALUES(?,?,?,?,?,?,?,?)""",(owner,kind,label,body,msg["chat_id"],msg["origin"],msg["created"],
                                  _digest(msg["content"]))).lastrowid


def _hide(db, chat, origin, owner, text):
    db.execute("INSERT OR IGNORE INTO pm_hidden VALUES(?,?,?,?)", (chat,origin,owner,_norm(text)))


def _retire(db, row, why):
    db.execute("INSERT INTO pm_changes VALUES(?,?,?,?,?,?)",
               (row["id"],row["body"],row["chat"],row["origin"],row["stamp"],why))
    phrase = _body(row) if len(_norm(row["body"]))<=2 or _norm(row["body"]) in ("нет","yes") else row["body"]
    _hide(db,row["chat"],row["origin"],row["owner"],phrase)
    db.execute("UPDATE pm_facts SET live=0 WHERE id=?",(row["id"],))


def _capture(db,msg,scope,explicit=False):
    existing=db.execute("SELECT * FROM pm_facts WHERE chat=? AND origin=? AND live=1",
                        (msg["chat_id"],msg["origin"])).fetchall()
    for row in existing:
        if row["digest"]==_digest(msg["content"]):
            return row["id"]
        db.execute("UPDATE pm_facts SET live=0 WHERE id=?",(row["id"],))
    if msg["role"]!="user":
        return None
    proposal=_candidate(msg["content"].strip())
    if not proposal:
        return None
    kind,label,body=proposal
    normalized=_norm(body)
    for hidden in db.execute("SELECT * FROM pm_hidden"):
        identity=(msg["chat_id"],msg["origin"])==(hidden["chat"],hidden["origin"])
        same_scope=not scope.for_chat(hidden["owner"]) or scope.for_chat(msg["chat_id"])==scope.for_chat(hidden["owner"])
        if identity or (not explicit and same_scope and _has(normalized,hidden["phrase"])):
            return None
    previous=None
    if label or kind=="next":
        pool=[f for f in _available(db,scope) if _norm(f["label"])==_norm(label) and
              (label or f["kind"]==kind) and
              (f["owner"]==msg["chat_id"] or scope.code and scope.for_chat(f["owner"])==scope.code)]
        if len(pool)==1:
            previous=pool[0]
            if _norm(previous["body"])==normalized:
                return previous["id"]
            if (msg["created"],msg["message_id"]) < (previous["stamp"],previous["message_id"]):
                _hide(db,msg["chat_id"],msg["origin"],msg["chat_id"],body)
                return None
    return _save(db,msg,kind,label,body,previous["owner"] if previous else msg["chat_id"],previous)


def index_archive(batch=128):
    """Process only new/edited source messages. Archive commands are never executed."""
    with mem._db(True) as db:
        records=db.execute(_source_sql+"JOIN pm_queue q ON q.mid=m.id ORDER BY m.created,m.id LIMIT ?",
                           (max(1,min(1000,int(batch))),)).fetchall()
        scope=Scope(db,None)
        for m in records:
            scope.chat=m["chat_id"]
            scope.code=scope.for_chat(scope.chat)
            _capture(db,m,scope)
        db.executemany("DELETE FROM pm_queue WHERE mid=?",[(m["message_id"],) for m in records])
        return len(records)


def recall(query, chat_id, linked=None, limit=4):
    with mem._db() as db:
        scope=Scope(db,chat_id,query,linked)
        terms=_tokens(query)
        ranked=[]
        for row in _available(db,scope):
            row_project=scope.for_chat(row["owner"]) or scope.in_text(_body(row))
            local=row["owner"] in (chat_id,linked) or bool(scope.code and scope.code==row_project)
            overlap=len(terms & _tokens(_body(row)))
            if local or overlap or row["kind"]=="pref" and not scope.for_chat(row["owner"]):
                ranked.append((overlap,bool(local),row["stamp"],row["id"],_hit(row,scope)))
    return visible([entry[-1] for entry in sorted(ranked,reverse=True)],chat_id,query,linked)[:max(0,limit)]


def _identity(db, entry):
    mid=entry.get("message_id",entry.get("id"))
    if type(mid) is not int:
        return None
    m=db.execute(_source_sql+"WHERE m.id=?",(mid,)).fetchone()
    if m and (not entry.get("chat_id") or entry["chat_id"]==m["chat_id"]) and (not entry.get("origin") or entry["origin"]==m["origin"]):
        return m
    if entry.get("origin") and entry.get("chat_id"):
        return db.execute(_source_sql+"WHERE m.chat_id=? AND m.origin=?",(entry["chat_id"],entry["origin"])).fetchone()
    return None


def link_answer(answer_id, sources):
    if not sources:
        return
    with mem._db(True) as db:
        aid=db.execute("SELECT chat_id,origin FROM messages WHERE id=? AND role='assistant'",(answer_id,)).fetchone()
        if not aid:
            return
        for item in sources:
            src=_identity(db,item)
            if src:
                db.execute("INSERT OR IGNORE INTO pm_links VALUES(?,?,?,?)",(*aid,src["chat_id"],src["origin"]))


def _excluded_by_text(text,phrases):
    if not phrases:
        return False
    normalized=_norm(text)
    return any((_has(normalized,p) if len(p)>2 else normalized==p) for p in phrases)


def _hidden_ancestor(db, chat, origin, phrases, cache):
    # An archived duplicate may have a different origin from the record a user
    # forgot. Check the answer's actual source chain as well as the identity bans.
    ancestors=db.execute("""WITH RECURSIVE parents(chat,origin) AS (
        SELECT source_chat,source_origin FROM pm_links WHERE answer_chat=? AND answer_origin=?
        UNION SELECT l.source_chat,l.source_origin FROM pm_links l JOIN parents p
        ON l.answer_chat=p.chat AND l.answer_origin=p.origin)
        SELECT p.chat,p.origin,m.content FROM parents p LEFT JOIN messages m
        ON m.chat_id=p.chat AND m.origin=p.origin""",(chat,origin))
    for parent_chat,parent_origin,content in ancestors:
        key=parent_chat,parent_origin,tuple(phrases)
        if key not in cache:
            live=db.execute("SELECT digest FROM pm_facts WHERE chat=? AND origin=? AND live=1",
                            (parent_chat,parent_origin)).fetchone()
            live_source=bool(content and live and live[0]==_digest(content))
            cache[key]=content is None or (not live_source and _excluded_by_text(content,phrases))
        if cache[key]:
            return True
    return False


def visible(rows,chat_id=None,query="",linked=None):
    """Apply to archive hits, catalog cards, summaries, source lists and chat history."""
    if not rows:
        return []
    with mem._db() as db:
        scope=Scope(db,chat_id,query,linked)
        hidden=list(db.execute("SELECT owner,phrase FROM pm_hidden WHERE phrase<>''"))
        blocked=set(tuple(x) for x in db.execute("""WITH RECURSIVE excluded(chat,origin) AS (
            SELECT chat,origin FROM pm_hidden WHERE chat<>'' UNION SELECT l.answer_chat,l.answer_origin
            FROM pm_links l JOIN excluded e ON e.chat=l.source_chat AND e.origin=l.source_origin)
            SELECT * FROM excluded"""))
        output=[]
        ancestor_cache={}
        for entry in rows:
            item=dict(entry)
            msg=_identity(db,item)
            if not msg and type(item.get("message_id",item.get("id"))) is int:
                continue
            cid=item.get("chat_id") or (msg["chat_id"] if msg else None)
            text=item.get("text",item.get("content",item.get("summary","")))
            project=scope.for_chat(cid)
            fact=None
            if item.get("fact_id"):
                fact=db.execute(_fact_sql+"AND f.id=?",(item["fact_id"],)).fetchone()
                if not fact or not msg or (msg["chat_id"],msg["origin"])!=(fact["chat"],fact["origin"]) or fact["digest"]!=_digest(msg["content"]):
                    continue
                text=_body(fact)
                item["text"]=text
            elif msg:
                if ("text" in item and text not in msg["content"]) or (
                    "content" in item and item["content"]!=msg["content"]
                ):
                    continue
            if msg:
                id_key="message_id" if "message_id" in item else "id"
                item[id_key]=msg["message_id"]
            scope_evidence=text if fact or not msg else msg["content"]
            if chat_id and not scope.accepts(fact["owner"] if fact else cid,scope_evidence) and not (fact and fact["kind"]=="pref" and not scope.for_chat(fact["owner"])):
                continue
            if msg and (msg["chat_id"],msg["origin"]) in blocked:
                continue
            if msg and not fact and msg["role"]=="user":
                command=_commands.match(msg["content"].strip())
                if command and (command.lastgroup!="correct" or db.execute(
                    "SELECT 1 FROM pm_control WHERE chat=? AND origin=?",(msg["chat_id"],msg["origin"])).fetchone()):
                    continue
            phrases=[h["phrase"] for h in hidden if not scope.for_chat(h["owner"]) or scope.for_chat(h["owner"]) in (project,scope.code) or not project]
            check=text if fact or not msg else msg["content"]
            # A confirmed correction may retain words from the retired value
            # (e.g. VMware -> VMware ESXi), or explicitly reinstate it.
            if not fact and _excluded_by_text(check,phrases):
                continue
            if phrases and msg and msg["role"]=="assistant" and _hidden_ancestor(db,cid,msg["origin"],phrases,ancestor_cache):
                continue
            if any(_has(_norm(item.get("title","")),p) for p in phrases):
                item["title"]="Исходный чат"
            if msg:
                item.update(origin=msg["origin"],created=msg["created"])
            output.append(item)
        return output


def provenance(sources):
    hits=[]
    with mem._db() as db:
        for item in sources:
            m=_identity(db,item)
            if not m:
                continue
            hit=dict(item,chat_id=m["chat_id"],message_id=m["message_id"],origin=m["origin"],
                     title=m["title"],created=m["created"],source=m["source"])
            if not hit.get("fact_id"):
                old=hit.get("text","")
                if old and old not in m["content"] and not item.get("origin"):
                    continue
                hit["text"]=old if old and old in m["content"] else m["content"][:1150]
                hit["quote"]=hit["text"]
            else:
                fact=db.execute(_fact_sql+"AND f.id=?",(hit["fact_id"],)).fetchone()
                if fact and fact["body"] in m["content"]:
                    hit["quote"]=fact["body"]
            hits.append(hit)
    return visible(hits)


def history_evidence(answer, chat_id, linked=None):
    """Return matching user turns actually supplied when the cited answer was generated."""
    terms=_tokens(answer["content"])
    if not terms:
        return []
    with mem._db() as db:
        rows=db.execute(_source_sql+"""JOIN pm_links l ON m.chat_id=l.source_chat AND m.origin=l.source_origin
            WHERE l.answer_chat=? AND l.answer_origin=? AND m.role='user' ORDER BY m.created DESC""",
            (chat_id,answer["origin"])).fetchall()
    candidates=[]
    for row in rows:
        content=row["content"].strip()
        overlap=terms & _tokens(content)
        if not overlap or content.endswith("?"):
            continue
        if len(overlap)==1 and len(next(iter(overlap)))<4:
            continue
        token=max(overlap,key=len)
        offset=max(0,content.casefold().replace("ё","е").find(token)-100)
        quote=content[offset:offset+420]
        hit={k:row[k] for k in ("chat_id","message_id","origin","source","title","created")}
        candidates.append((len(overlap),dict(hit,text=quote,quote=quote)))
    ranked=[item for _,item in sorted(candidates,key=lambda pair:-pair[0])]
    return visible(ranked,chat_id,linked=linked)[:3]


def _select_target(db,scope,selector,mid):
    """Prefer explicit stable IDs. Words must identify one stored fact or one exact source."""
    target=selector.strip().strip("«»\"").strip()
    fact_id=re.fullmatch(r"(?:#|факт\s*[:#]?\s*)(\d+)",target,re.I)
    msg_id=re.fullmatch(r"(?:сообщение|message)\s*[:#]\s*(\d+)",target,re.I)
    if msg_id:
        source=db.execute(_source_sql+"WHERE m.id=? AND m.id<>?",(int(msg_id[1]),mid)).fetchone()
        if source and scope.accepts(source["chat_id"],source["content"]):
            fact=db.execute(_fact_sql+"AND f.chat=? AND f.origin=?",(source["chat_id"],source["origin"])).fetchone()
            return fact,source,None
        return None,None,"В этом проекте исходное сообщение не найдено."
    facts=list(_available(db,scope))
    if fact_id:
        matches=[f for f in facts if f["id"]==int(fact_id[1])]
    else:
        norm=_norm(target)
        if not norm:
            return None,None,"Укажите номер факта, текст или сообщение:123."
        matches=[f for f in facts if norm in (_norm(f["label"]),_norm(f["body"]),_norm(_body(f)))]
        if not matches:
            matches=[f for f in facts if _has(_norm(_body(f)),norm)]
    if len(matches)==1:
        return matches[0],None,None
    if len(matches)>1:
        options=", ".join(f"#{r['id']}" for r in matches[:8])
        return None,None,"Нашлось несколько фактов. Укажите номер: "+options+"."
    if not fact_id:
        # Require an exact archived message; lexical fragments can span multiple chats.
        terms=[w for w in _norm(target).split() if len(w)>1][:6]
        if terms:
            phrase=" AND ".join('"'+w+'"' for w in terms)
            records=db.execute(_source_sql+"""WHERE m.id<>? AND m.id IN (
                SELECT k.message_id FROM memory_fts JOIN chunks k ON k.id=memory_fts.rowid
                WHERE memory_fts MATCH ?)""",(mid,phrase))
            records=[r for r in records if _norm(r["content"])==_norm(target) and scope.accepts(r["chat_id"],r["content"])]
            if len(records)==1:
                return None,records[0],None
            if len(records)>1:
                return None,None,"Найдено несколько сообщений. Укажите сообщение:ID из источников."
    return None,None,"Совпадение не найдено. Укажите номер факта из «что ты помнишь?» или сообщение:ID из источников."


def _result(text,sources=()):
    return {"text":text,"sources":list(sources)}


def _process(db, msg, linked):
    text=msg["content"].strip()
    scope=Scope(db,msg["chat_id"],text,linked)
    command=_commands.match(text)
    if not command:
        fid=_capture(db,msg,scope,explicit=bool(_remember.match(text)))
        if _remember.match(text):
            if fid is None:
                return _result("Укажите один факт одной строкой, например «запомни: платформа = VMware».")
            fact=db.execute(_fact_sql+"AND f.id=?",(fid,)).fetchone()
            return _result(f"Запомнил факт #{fid}: "+_body(fact),[_hit(fact,scope)])
        return None
    arg=text[command.end():].strip()
    action=command.lastgroup
    if action=="project":
        name=_set_project(db,msg["chat_id"],arg)
        return _result("Текущий проект: "+name+"." if name else "Привязка чата к проекту снята.")
    if action=="list":
        facts=list(_available(db,scope))[:20]
        sources=[_hit(row,scope) for row in facts]
        if not facts:
            return _result("В этой памяти пока нет сохранённых фактов.")
        return _result("Сохранённые факты:\n"+"\n".join(f"#{r['id']} · {_labels[r['kind']]} — {_body(r)}" for r in facts),sources)
    new_value=None
    if action=="correct":
        parts=re.split(r"\s+(?:на|->|→)\s+|\s*=>\s*",arg,maxsplit=1,flags=re.I)
        if len(parts)!=2:
            # Leave normal editing requests such as "исправь ошибки в коде" to the model.
            if not re.match(r"^(?:#\d|факт\b|память\b|сообщение\s*[:#]|message\s*[:#])",arg,re.I):
                return None
            return _result("Укажите исправление в виде «исправь #12 на новое значение».")
        arg,new_value=parts
        new_value=new_value.strip()
        if not _norm(new_value) or len(new_value)>1100 or "\n" in new_value:
            return _result("Новое значение должно занимать одну строку до 1100 символов.")
    row,raw,error=_select_target(db,scope,arg,msg["message_id"])
    if error:
        if action=="correct" and error.startswith("Совпадение") and not re.match(r"^(?:#\d|факт\b|сообщение\s*[:#]|message\s*[:#])",arg,re.I):
            return None
        return _result(error)
    if row:
        if action=="forget":
            _retire(db,row,"забыто")
        elif _norm(new_value)==_norm(row["body"]):
            return _result(f"Факт #{row['id']} уже содержит это значение.")
        else:
            fid=_save(db,msg,row["kind"],row["label"],new_value,row["owner"],row)
    else:
        _hide(db,raw["chat_id"],raw["origin"],raw["chat_id"],raw["content"])
        if action=="correct":
            fid=_save(db,msg,"fact","",new_value,raw["chat_id"])
    if action=="forget":
        return _result("Исключил запись из памяти для будущих ответов. История переписки сохранена.")
    current=db.execute(_fact_sql+"AND f.id=?",(fid,)).fetchone()
    return _result(f"Исправил факт #{fid}: "+_body(current),[_hit(current,scope)])


def handle_turn(chat_id, message_id, linked=None):
    with mem._db(True) as db:
        msg=db.execute(_source_sql+"WHERE m.chat_id=? AND m.id=? AND m.role='user'",(chat_id,message_id)).fetchone()
        if not msg:
            raise ValueError("Исходное сообщение пользователя не найдено.")
        prior=db.execute("SELECT result FROM pm_control WHERE chat=? AND origin=?",(chat_id,msg["origin"])).fetchone()
        if prior:
            return json.loads(prior[0])
        result=_process(db,msg,linked)
        db.execute("DELETE FROM pm_queue WHERE mid=?",(message_id,))
        if result is not None:
            db.execute("INSERT INTO pm_control VALUES(?,?,?)",(chat_id,msg["origin"],json.dumps(result,ensure_ascii=False)))
        return result
