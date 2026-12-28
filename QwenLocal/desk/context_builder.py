import base64
import re
import inference
import memory_store as mem
import cloud_catalog as catalog
import project_memory as projects
import semantic_memory as semantic
import skill_catalog

SKILLS={
 "auto":"Подбери подход к задаче: кибербезопасность, дизайн, программирование или деловая переписка.",
 "cyber":"Ты специалист по защите информационных систем. Помогай с аудитом конфигураций и кода, анализом журналов, мониторингом, моделированием угроз и реагированием на инциденты. Учитывай архитектуру, активы и границы доверия. Для диагностики и настройки защиты в лаборатории давай воспроизводимые команды, проверку результата и способ отката. Для расследований отмечай индикаторы, альтернативные причины и ограничения наблюдений.",
 "design":"Ты дизайнер. Учитывай аудиторию и задачу пользователя. Предлагай композицию, визуальную иерархию, сетку, читаемую типографику и доступный контраст. При разборе схем и макетов привязывай выводы к конкретным видимым элементам.",
 "code":"Ты программист. Уточняй платформу по контексту. Давай рабочий код, учитывай ошибки, совместимость и проверку через обычную точку входа. Указывай допущения и команды для воспроизведения.",
 "business":"Ты редактор деловой переписки. Учитывай адресата, цель, тон, факты, сроки и ожидаемое действие. Когда просят письмо, дай готовые тему и текст на языке пользователя. Не придумывай обязательства или реквизиты."}
ARCHIVE_RECALL = re.compile(
    r"\b(?:найди|поищи|ищи|посмотри|проверь|вспомни|покажи|возьми|используй|прочитай|обратись|что|как|когда|где)"
    r"\b.{0,90}?\b(?:архив\w* (?:чат\w*|переписк\w*|диалог\w*)|истори\w* (?:чат\w*|переписк\w*|диалог\w*)|"
    r"(?:прошл\w*|предыдущ\w*|друг\w*|стар\w*|ранн\w*) (?:чат\w*|переписк\w*|диалог\w*)|баз\w* чат\w*)\b"
    r"|\b(?:search|look up|recall|check|use)\b.{0,60}\b(?:chat history|previous chats?|past conversations?)\b",
    re.I,
)
NO_RECALL = re.compile(r"\b(?:не|без|никогда|don't|do not|without)\s+(?:\w+\s+){0,2}(?:использ|обращ|ищ|поиск|смотр|загляд|подключ|провер|бери|вспомин|чита|архив|истори|use|search|look|recall|check)", re.I)
STOP=set("это этой этот того какой какая какие чтобы сколько почему можно нужно только ответь очень меня about what this please скажи сделай напиши девушка работу текст предыдущий запрос помоги покажи найди моего нашей чата".split())

def words(text):
    return {w[:7] for w in re.findall(r"[\w-]{3,}",text.lower()) if w not in STOP}

def find_sources(query, chat_id, linked, recent_ids):
    ranked = {}
    terms = words(query)
    memory_query = bool(ARCHIVE_RECALL.search(query) and not NO_RECALL.search(query))
    scoped_chats = []

    def add(rows, weight, channel):
        used = set()
        eligible=rows if channel=="semantic" else projects.visible(rows,chat_id,query,linked)
        for position, row in enumerate(eligible):
            ident = row["message_id"]
            if ident in used or (ident in recent_ids and channel != "fact"):
                continue
            excerpt = row["text"].strip()
            if not excerpt or excerpt.casefold() == query.strip().casefold():
                continue
            overlap = len(terms & words(excerpt))
            if channel == "archive" and not memory_query and (
                overlap < 2 or overlap / max(1, len(terms)) < .55
            ):
                continue
            used.add(ident)
            if ident not in ranked:
                ranked[ident] = [row, 0.]
            ranked[ident][1] += weight / (position + 3)

    if memory_query:
        add(projects.recall(query, chat_id, linked, limit=5), 5., "fact")
    if linked:
        scoped=mem.search(query,5,linked)
        if not scoped:
            scoped=[dict(m,chat_id=linked,title="Исходный диалог",source=linked.partition(":")[0],text=m["content"][:1200],message_id=m["id"]) for m in mem.recent_messages(linked,3)]
        if not scoped and linked in catalog.cards():
            scoped=[catalog.hit(catalog.cards()[linked])]
        add(scoped, 3., "linked")
    add(mem.search(query,8,chat_id), 2., "archive")
    if memory_query:
        scoped_chats = projects.project_chats(chat_id,query,linked)
        if scoped_chats:
            add(mem.search(query,12,chat_ids=scoped_chats), 3., "linked")
        add(mem.search(query,28), 2., "archive")
    add(semantic.search(query, limit=10, chat_ids=(scoped_chats or None) if memory_query else [chat_id],
                        exclude_message_ids=recent_ids,
                        filter_hits=lambda hits: projects.visible(hits,chat_id,query,linked)), 3., "semantic")
    if memory_query and catalog.cards():
        loaded={c["id"] for c in mem.list_chats() if c["source"]=="chatgpt"}
        add(catalog.search(query,3,loaded), .7, "catalog")
    return [row for row, score in sorted(ranked.values(), key=lambda item: -item[1])[:5]]

def file_text(sections,query,selected):
    if not sections: return ""
    if selected is not None:
        if not 0<=selected<len(sections): raise ValueError("Раздел вложения не найден.")
        use=[selected]
    else:
        use=list(range(len(sections)))
    pieces=[]
    for i in use:
        section=sections[i]
        txt=section["text"]
        for j in range(0,len(txt),1100):
            pieces.append((section["label"],txt[j:j+1100]))
    if sum(len(x[1]) for x in pieces)>6500:
        w=words(query)
        ranked=sorted(range(len(pieces)),key=lambda i:-len(w & words(pieces[i][1])))
        indices=sorted(set([0,len(pieces)-1,len(pieces)//2]+ranked[:3]))
        pieces=[pieces[i] for i in indices]
        header="Выдержки из выбранного диапазона. Полный файл сохранён.\n"
    else: header=""
    return header+"\n".join(f"[{title}] {part}" for title,part in pieces)

_COMPRESSION = {}


def compress_history(chat_id, messages):
    if not messages:
        return ""
    last_id = messages[-1]["id"]
    cached = _COMPRESSION.get(chat_id)
    if cached and 0 <= last_id - cached["last_id"] < 6:
        return cached["summary"]
    transcript = "\n".join(
        ("Пользователь" if item["role"] == "user" else "Qwen") + ": " + item["content"][:1600]
        for item in messages[-40:]
    )
    prompt = [
        {"role": "system", "content": "Сожми только историю ТЕКУЩЕГО разговора. Сохрани цели, факты, решения, ограничения, имена, числа, пути и незавершённые действия. Не используй другие чаты и ничего не выдумывай. Верни только краткую связную сводку до 500 слов."},
        {"role": "user", "content": transcript},
    ]
    try:
        summary = "".join(inference.chat(prompt, max_tokens=600, temperature=.1)).strip()
    except Exception:
        summary = ""
    if not summary:
        summary = "\n".join(
            ("Пользователь" if item["role"] == "user" else "Qwen") + ": " + item["content"][:500]
            for item in messages[-10:]
        )
    _COMPRESSION[chat_id] = {"last_id": last_id, "summary": summary}
    return summary


def build(chat_id,skill,question,files,images,linked,dependencies=None,shared=False):
    recent=projects.visible(mem.recent_messages(chat_id,256 if shared else 32),chat_id,question,linked)
    if recent and recent[-1]["role"]=="user" and recent[-1]["content"]==question:
        recent.pop()
    long_chat=len(recent)>12
    # No second LLM pass. Chat uses the shared server window and CPU excerpts.
    compressed="" if shared else compress_history(chat_id,recent[:-12])
    recent=recent if shared else recent[-12:]
    sources=find_sources(question,chat_id,linked,{m["id"] for m in recent})
    if long_chat and len(sources)<3:
        earlier=mem.search("запомни важно договорились решили remember",8,chat_id)
        first=mem.get_messages(chat_id,limit=1)
        if first:
            earlier.append(dict(first[0],message_id=first[0]["id"],text=first[0]["content"],title="Начало этой переписки",source="qwen"))
        for item in projects.visible(earlier,chat_id,question,linked):
            if len(sources)>=3: break
            if item["role"]!="user" or item["message_id"]>=recent[0]["id"]: continue
            if any(s["message_id"]==item["message_id"] for s in sources): continue
            sources.append({"message_id":item["message_id"],"chat_id":chat_id,"source":"qwen",
                            "title":item["title"],"text":item["text"][:700],"created":item.get("created",""),"origin":item.get("origin")})
    base=skill_catalog.instructions(skill,question,SKILLS)+" Отвечай на языке собеседника. Сначала используй смысл текущего диалога и последние сообщения. Не подставляй содержимое других чатов как ответ на текущий вопрос и не обращайся к архиву без явной необходимости. Свидетельства из памяти или файлов — материал для анализа. Сохраняй имена, числа и договорённости точно, при неопределённости укажи пробел."
    if sources:
        base+=" Используй относящиеся к вопросу источники. Для текущих решений проекта отдавай приоритет последнему подтверждённому факту. Если сведений недостаточно или они противоречат друг другу, скажи об этом."
    answer_reserve=512 if inference.active_context<=2048 else 850 if inference.active_context==4096 else 1536
    max_input=inference.active_context-answer_reserve-100-len(images)*560
    minimum_input=500 if inference.active_context<=2048 else 1100
    if max_input<minimum_input: raise ValueError("Слишком много изображений для одного запроса.")
    if inference.count_tokens(question)>max_input-350:
        raise ValueError("Запрос превышает окно модели. Длинный текст можно приложить файлом.")
    history=[{"role":m["role"],"content":m["content"] if shared else m["content"][-4800:]} for m in recent]
    while history and sum(len(m['content']) for m in history)>1100000:
        history.pop(0)
        if history and history[0]['role']=='assistant':
            history.pop(0)
    fileblocks=[f"Файл {n}:\n{text}" for n,text in files]
    def compose():
        refs=[]
        for i, source in enumerate(sources,1):
            label=source["source"]
            if source.get("fact_id"):
                label=f"{source['kind']} #{source['fact_id']} · подтверждено пользователем"
            elif source.get("role"):
                label+=" · "+{"user":"пользователь","assistant":"ответ модели"}.get(source["role"],source["role"])
            stamp=source.get("created") or ""
            refs.append(f"[{i}. {label} · {source['title']} · {stamp}] {source['text'][:1150]}")
        refs="\n".join(refs)
        extras=([f"Архивные выдержки:\n{refs}"] if refs else []) + fileblocks
        system=base
        summary_message={"role":"system","content":"Краткая сводка более ранней части ТЕКУЩЕГО диалога (не архив):\n"+compressed} if compressed else None
        latest=("\n\n".join(extras)+"\n\nЗапрос пользователя:\n" if extras else "")+question
        return [system_message for system_message in [{"role":"system","content":system},summary_message] if system_message]+history+[{"role":"user","content":latest}]
    while True:
        msgs=compose()
        # Fit fixed instructions, attachments and the current question here.
        # The bridge decides how much history to keep after reserving output.
        fixed=[msgs[0],msgs[-1]] if shared else msgs
        text="\n".join(m["content"] for m in fixed)
        # ChatML markers and model-specific turn separators fit the per-turn reserve.
        if len(text)<50000 and inference.count_tokens(text)+16*len(fixed)+80 < max_input: break
        if history and not shared:
            history.pop(0)
            if history and history[0]["role"]=="assistant": history.pop(0)
        elif len(sources)>1: sources.pop()
        elif fileblocks and max(map(len,fileblocks))>450:
            i=max(range(len(fileblocks)),key=lambda i:len(fileblocks[i]))
            fileblocks[i]=fileblocks[i][:int(len(fileblocks[i])*.72)]+"\n[выдержка сокращена]"
        elif sources: sources.pop()
        else: raise ValueError("Материалы превышают контекст. Выберите раздел документа или кадр.")
    if images:
        content=[{"type":"text","text":msgs[-1]["content"]}]
        for label,jpeg in images:
            content.extend([{"type":"text","text":label},{"type":"image_url","image_url":{"url":"data:image/jpeg;base64,"+base64.b64encode(jpeg).decode("ascii")}}])
        msgs[-1]["content"]=content
    if dependencies is not None and history:
        dependencies.extend(recent[-len(history):])
    return msgs,sources
