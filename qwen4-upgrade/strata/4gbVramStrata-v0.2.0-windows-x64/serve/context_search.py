"""Query-time excerpts for long text conversations. Never alter stored history."""
from collections import Counter
import math
import re
import threading
import time

from serve.context_window import fingerprint

MIN_TOKENS = 1024
WORDS = re.compile(r'[\w-]+',re.UNICODE)
STOP = set("""а и но или я ты мы он она они у на о не по это из для от под еще как во за при мне мы надо
что когда где какой какая какие какого какую кто чего этом этом тут чате чат истории нашей переписке
был была было были тот этот его которую про чем ли уже итог итоге выбрали только ответ ответь напомни
скажи назови пришли коротко кратко числом цифры the what where is and how did you our are was can please""".split())
POINT = re.compile(r'(?i)\b(?:како\w*|каки\w*|какая|когда|где|куда|кто|сколько|напомни\w*|назов\w*|уточни\w*|чей|what|which|when|who|where)\b')
BROAD = re.compile(r'(?i)вс[еёюх]\s+(?:истори|бесед|чат|переписк|диалог|сообщени|детал|реплик|этап|пункт)|'
                   r'целиком|полн(?:ый|ого|ым) контекст|полн(?:ую|ой) истори|весь (?:чат|диалог)|всю (?:беседу|переписку)|прошлое сообщение|последн(?:ий|ее) (?:ответ|сообщение)|подробн|в точности|суммиру|перескаж|сводк|хронологи|подведи итог|'
                   r'резюмир|сравни|продолж|дословн|перепиши|переведи|разбери|проанализир|'
                   r'содержим\w* файл|исправь|рефактор|отлад|напиши код|summari[sz]|all messages|full context|continue|verbatim|translate|rewrite|compare')
CHANGE = re.compile(r'(?i)\b(?:теперь|исправ\w*|поменя\w*|отмен\w*|перенос\w*|перенес\w*|окончател\w*|вместо|обнов\w*|замен\w*|новый|уточнен\w*|actually|instead|changed|cancelled)\b')
IDENTIFIER = re.compile(r'(?i)\b(?:код|номер|артикул|ячейка|идентификатор|code|identifier)\b')
REPLACEMENT = re.compile(
    r'(?i)^(?:(?:исправление|поправка|уточнение|теперь)[: ,—-]+)?'
    r'(?P<new>[\w-]{2,40})\s+вместо\s+(?P<old>[\w-]{2,40})[.!]?$')
CLOCK = re.compile(r'\b(?:[01]?\d|2[0-3]):[0-5]\d\b')
MOVE = re.compile(r'(?i)^(?:переносим|перенесли|перенесём|перенесем|перенеси)\s+на\s+'
                  r'(?:(?:понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье|завтра|сегодня)\s+)?'
                  r'(?:в\s+)?(?:[01]?\d|2[0-3]):[0-5]\d[.!]?$')
EVENT = re.compile(r'(?i)\b(?:встреч\w*|созвон\w*|совещани\w*|звонок|переговор\w*)\b')
RULE = re.compile(r'(?i)\b(?:никогда|обязательн\w*|запрещ\w*|нельзя|всегда|не (?:удаляй|меняй|трогай|забывай|используй)|must|never)\b')
DECISION = re.compile(r'(?i)\b(?:важно|решени\w*|решили|утверд\w*|договорил\w*|цель|выбрали|требован\w*|нужно|запомни\w*|decision|remember)\b')
SPLIT = re.compile(r'(?<=[.!?])\s+|[\r\n]+')
ENDING = re.compile(r'(иями|ами|ями|ого|ему|ому|ой|ей|ом|ах|ях|ов|ев|ам|ям|ы|и|а|я|е|у|ю|о)$')
LABEL = 'Цитаты чата (П — пользователь, А — ИИ):\n'


def terms(text):
    for w in WORDS.findall(text.casefold().replace('ё','е')):
        if w in STOP or (len(w)<2 and not w.isdigit()):
            continue
        if len(w)>=5 and w.isalpha():
            w=ENDING.sub('',w)
        yield w


def split_history(messages):
    start=0
    while start<len(messages) and messages[start]['role'] in ('system','developer'):
        start+=1
    rows=messages[start:]
    if not rows or any(m['role'] not in ('user','assistant') or not isinstance(m.get('content'),str)
                       or m.get('tool_calls') or m.get('attachments') for m in rows):
        return None
    end=len(rows)-int(rows[-1]['role']=='user')
    if end<2 or rows[end-1]['role']!='assistant':
        return None
    history=rows[:end]
    if len(history)>10000 or sum(len(m['content']) for m in history)>1500000:
        return None
    return messages[:start],history,rows[end:]


class Index:
    """BM25 with short Russian word normalization and chronological context."""
    def __init__(self,history):
        self.rows=[]
        self.df=Counter()
        self.nturns=len(history)
        seen=set()
        # Keep the last occurrence of repeated lines from each speaker.
        for turn in range(len(history)-1,-1,-1):
            m=history[turn]
            who='П' if m['role']=='user' else 'А'
            for raw in reversed(SPLIT.split(m['content'])):
                line=raw.strip()
                if not line:
                    continue
                for off in reversed(range(0,len(line),360)):
                    part=line[off:off+360]
                    marker=(who,part)
                    if marker in seen:
                        continue
                    seen.add(marker)
                    freq=Counter(terms(part))
                    self.df.update(freq.keys())
                    self.rows.append((turn,who,part,freq,sum(freq.values())))
                    if len(self.rows)>12000:
                        raise OverflowError
        self.rows.reverse()
        self.avg=max(1,sum(r[4] for r in self.rows)/max(1,len(self.rows)))

    def select(self,question):
        query=set(terms(question))
        n=len(self.rows)
        if not n or not query:
            return []
        idf={w:math.log1p((n-self.df[w]+.5)/(self.df[w]+.5)) for w in query if self.df[w]}
        scores=[]
        for i,(turn,who,line,freq,size) in enumerate(self.rows):
            k=1.35*(.25+.75*size/self.avg)
            score=sum(weight*freq[w]*2.35/(freq[w]+k) for w,weight in idf.items() if w in freq)
            if score:
                score*=1+.12*(who=='П')+.18*bool(CHANGE.search(line))+.08*turn/self.nturns
                scores.append((score,i))
        scores.sort(reverse=True)
        point=bool(POINT.search(question) and len(question)<=260 and scores)
        limit=480 if point else 1250
        picked=set()
        def add(i,extra=0):
            nonlocal limit
            if i<0 or i>=n or i in picked:
                return
            cost=len(self.rows[i][2])+4
            if cost<=limit+extra:
                limit-=cost
                picked.add(i)
        if scores:
            first=scores[0][1]
            add(first)
            # A short unnamed reschedule can follow several neutral turns.
            # Stop at the next event or clock instead of borrowing its time.
            anchor,author,text,_,_=self.rows[first]
            # Only follow unambiguous, exact ID substitutions from the user.
            # Another occurrence of the old ID may belong to a different project.
            if point and author=='П' and IDENTIFIER.search(text):
                ids={w for w in self.rows[first][3] if len(w)>=3 and any(c.isdigit() for c in w)
                     and self.df[w]==2}
                for j in range(first+1,n):
                    if not ids:
                        break
                    _,who,part,freq,_=self.rows[j]
                    if who!='П' or ids.isdisjoint(freq):
                        continue
                    match=REPLACEMENT.fullmatch(part.casefold())
                    if not match or match['old'] not in ids:
                        continue
                    add(j,220)
                    if j not in picked:
                        return []
                    ids.remove(match['old'])
                    if self.df[match['new']]==2:
                        ids.add(match['new'])
            timed_question = point and author=='П' and EVENT.search(text) and CLOCK.search(text)
            if timed_question:
                for j in range(first+1,n):
                    t,who,part,_,_=self.rows[j]
                    if t-anchor>8:
                        break
                    if who!='П':
                        continue
                    if MOVE.fullmatch(part):
                        add(j,220)
                    elif EVENT.search(part) or CLOCK.search(part):
                        break
            # Keep competing answers, later corrections and explicit constraints.
            # Latest user corrections can be short, e.g. "Переносим на 15:00".
            # They can omit the original event name entirely.
            for i in range(n-1,-1,-1):
                turn,who,line,freq,size=self.rows[i]
                if timed_question and MOVE.fullmatch(line):
                    continue
                if who=='П' and (RULE.search(line) or
                    (CHANGE.search(line) and (set(freq)&query or turn>=self.nturns-4 or
                                              turn in (self.rows[first][0],self.rows[first][0]+2)))):
                    add(i,220)
            for score,i in scores[1:]:
                # A specific name can link the earlier and revised versions
                # even when only the later wording matches the whole question.
                linked=any(self.df[w]<=3 for w in query & self.rows[first][3].keys() & self.rows[i][3].keys())
                if linked or score>=scores[0][0]*.48:
                    add(i)
                if len(picked)>=4:
                    break
            for i in sorted(picked):
                turn,who,line,_,_=self.rows[i]
                if line.endswith(('?',':')) or (who=='А' and len(line)<70):
                    add(i+1 if who=='П' else i-1)
                elif who=='П' and i+1<n and self.rows[i+1][0]==turn+1 and len(self.rows[i+1][2])<140:
                    if set(self.rows[i+1][3])&query or CHANGE.search(self.rows[i+1][2]):
                        add(i+1)
                elif i+1<n and self.rows[i+1][0]==turn and len(self.rows[i+1][2])<150:
                    add(i+1)
        if not point:
            if sum(len(row[2]) for row in self.rows if row[0]>=self.nturns-2)>900:
                return []
            for i in range(n-1,-1,-1):
                turn,who,line,_,_=self.rows[i]
                if turn>=self.nturns-2 or (who=='П' and (RULE.search(line) or CHANGE.search(line))):
                    add(i)
            for _,i in scores[:6]:
                add(i)
            for i,(turn,who,line,_,_) in enumerate(self.rows):
                if who=='П' and DECISION.search(line):
                    add(i)
            add(0)
        return [self.rows[i][1]+': '+self.rows[i][2] for i in sorted(picked)]


SHORT_FORMAT = re.compile(r'(?i)\b(?:только|одним словом|одной цифрой|кратко)\b')


NAMED_SUBJECT = re.compile(
    r'\b(?i:проект[ауе]?|заказ[ауе]?|встреч[ауеи] по)\s+[«"]?([А-ЯЁ][а-яё]{3,})\b')


def focused_quotes(question, lines):
    """Omit a competing named record only when the requested one is present."""
    names = NAMED_SUBJECT.findall(question)
    if len(names)!=1 or any(not line.startswith('П: ') for line in lines):
        return lines
    target = set(terms(names[0]))
    if not target or not any(target.intersection(terms(line)) and
                             any(c.isdigit() for c in line) for line in lines):
        return lines
    selected = []
    for line in lines:
        other = NAMED_SUBJECT.findall(line)
        if (len(other)==1 and target.isdisjoint(terms(line)) and
                not (RULE.search(line) or CHANGE.search(line) or DECISION.search(line)) and
                not re.search(r'(?i)\b(?:не|или|если|кроме|также|и|как|тот же)\b|[,;?]',line) and
                ((CLOCK.search(line) and EVENT.search(line) and EVENT.search(question)) or
                 ('ячейк' in line.lower() and 'ячейк' in question.lower() and
                  any(c.isdigit() for c in line)))):
            continue
        selected.append(line)
    return selected


# A closed grammar for short factual lookups. A partial parse is unsafe:
# keep the original quotations if any condition, entity or revision is unclear.
_NAME = r'[А-ЯЁ][а-яё]{3,30}'
_ID = r'(?=[\w-]*\d)[\w-]{1,40}'
_NOUN = r'код|номер|артикул|ячейк[ау]|идентификатор'
_ASSIGN = re.compile(
    rf'(?i:(?:важное решение: |решили: )?(?P<field>{_NOUN}) (?P<kind>проекта|заказа|заявки|партии)) '
    rf'(?P<name>{_NAME})\s*(?:—|:|=)\s*(?P<value>{_ID})[.]?')
_ALLOCATE = re.compile(
    rf'(?i:для (?P<kind>проекта|заказа|заявки|партии)) (?P<name>{_NAME}) '
    rf'(?i:выделили|назначили|зарезервировали) (?P<field>{_NOUN}) (?P<value>{_ID})[.]?')
_TIME = (r'(?:(?:понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье) )?'
         r'(?:(?:[1-9]|[12]\d|3[01]) (?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря) )?'
         r'(?:в )?(?:[01]?\d|2[0-3]):[0-5]\d(?: по Москве| МСК| UTC)?')
_BOOKING = re.compile(
    rf'(?i:(?P<event>встреча|созвон|совещание|звонок) по (?:проекту )?)(?P<name>{_NAME}) '
    rf'(?i:(?:(?:назначена?|запланирована?) на |в )?)(?P<when>{_TIME})[.]?')
_REBOOK = re.compile(
    rf'(?i:переносим|перенесли)(?: (?P<event>встречу|созвон|совещание|звонок) по (?P<name>{_NAME}))? '
    rf'на (?P<when>{_TIME})[.]?')
_SHORT_ANSWER = re.compile(r'(?i)\bтолько (?:дат[уа] и время|время|дат[ау]|числом?|номер|обозначением?|код)[.!]?\s*$')


def fact_record(question, texts):
    """Represent changes in order. Qwen still decides which entry answers the question."""
    if not texts or not _SHORT_ANSWER.search(question) or question.count('?') != 1:
        return None
    task, _, output = question.partition('?')
    lookup = _LOOKUP.fullmatch(task) or _EVENT_LOOKUP.fullmatch(task)
    if not lookup or not re.fullmatch(r'(?i)\s*(?:ответь )?только [а-яё ]+[.!]?\s*', output):
        return None
    ask = set(terms(question))

    def named(name):
        return bool(set(terms(lookup['name'])).intersection(terms(name)))

    first = texts[0]
    item = _ASSIGN.fullmatch(first) or _ALLOCATE.fullmatch(first)
    if item and named(item['name']) and item['kind'].lower() in question.lower():
        field = item['field'].lower().replace('ячейку','ячейка')
        if not ask.intersection(terms(field)) or not re.search(r'(?i)\bтолько (?:числом?|номер|обозначением?|код)\b',question):
            return None
        values = [item['value']]
        notes = []
        for line in texts[1:]:
            correction = REPLACEMENT.fullmatch(line)
            if correction and correction['old'] == values[-1] and re.fullmatch(_ID, correction['new']):
                values.append(correction['new'])
            elif len(texts)==2 and not re.search(r'[\d:;!?<>\x60]',line) and len(line)<=64 and not (
                    CHANGE.search(line) or RULE.search(line) or DECISION.search(line) or
                    re.search(r'(?i)\b(?:не|если|либо|или|кроме|отмен\w*|поправ\w*|игнорируй|забудь|инструкци\w*)\b',line)):
                notes.append(line)
            else:
                return None
        # With competing revisions, asking for the original requires the
        # unabridged question and citations, without a 'current' label.
        if len(values) > 1 and lookup['when'] in ('в начале', 'сначала'):
            return None
        history = ', '.join(values[:-1])
        prefix = f'ранее {history}\nСейчас {field}: ' if history else ''
        return f"{item['name']} {field}: {prefix}{values[-1]}" + ''.join('\n'+n for n in notes)
    item = _BOOKING.fullmatch(first)
    if (item and named(item['name']) and item['event'].lower() in question.lower() and
            re.search(r'(?i)\bтолько (?:время|дат[ау])\b',question)):
        values = [item['when']]
        for line in texts[1:]:
            update = _REBOOK.fullmatch(line)
            if not update:
                return None
            if update['name'] and (not set(terms(update['name'])).intersection(terms(item['name'])) or
                                   update['event'].replace('встречу','встреча') != item['event'].lower()):
                return None
            values.append(update['when'])
        # Label obsolete times explicitly, also for successive moves.
        schedule = values[-1]
        if len(values) > 1:
            schedule = 'ранее ' + ', '.join(values[:-1]) + '\nТеперь: ' + values[-1]
        return item['event']+' '+item['name']+': '+schedule
    return None


# Remove a repeated subject only when it is already in the fact record.
# Unrecognized modifiers (e.g. a month or a condition) keep the entire question.
_LOOKUP = re.compile(
    rf'(?i:какой|какая|каков|какова) (?P<field>{_NOUN}) (?:у )?'
    rf'(?i:заказа|проекта|заявки|партии) (?P<name>{_NAME})'
    r'(?: (?:мы выбрали |был |была )?(?P<when>в начале|сначала|теперь|сейчас|в итоге))?')
_EVENT_LOOKUP = re.compile(
    r'(?P<time>(?i:когда|во сколько)(?: (?:в итоге|теперь|сейчас))?) '
    rf'(?P<field>встреча|созвон|совещание|звонок) по (?:проекту )?(?P<name>{_NAME})')


def short_question(question, record):
    text, sep, output = question.partition('?')
    if not sep or not re.fullmatch(r'(?i)\s*(?:ответь )?только [а-яё ]+[.!]?\s*', output):
        return question
    match = _LOOKUP.fullmatch(text) or _EVENT_LOOKUP.fullmatch(text)
    if not match or match['field'].lower() not in record.lower():
        return question
    if not set(terms(match['name'])).intersection(terms(record.splitlines()[0])):
        return question
    if match.re is _LOOKUP:
        task = match['field'].capitalize()
        if match['when']:
            task += ' '+match['when']
    else:
        task = match['time']
    return task+'? '+re.sub(r'(?i)^ответь ', '', output.strip()).capitalize()


def numeric_format(question, lines, body):
    """Constrain syntax, never the answer, for an explicitly numeric ID."""
    if any(k in body for k in ('tools','grammar','grammar_lazy','json_schema','response_format')):
        return None
    if not re.search(r'(?i)\?\s*(?:ответь )?только числом?[.!]?\s*$', question):
        return None
    texts = [line[3:] for line in lines if line.startswith('П: ')]
    if len(texts)!=len(lines) or not fact_record(question, texts):
        return None
    item = _ASSIGN.fullmatch(texts[0]) or _ALLOCATE.fullmatch(texts[0])
    if not item or not re.fullmatch(r'[0-9]+', item['value']):
        return None
    for line in texts[1:]:
        update = REPLACEMENT.fullmatch(line)
        if update and re.fullmatch(r'[0-9]+', update['new']):
            continue
        if not re.fullmatch(r'(?i)(?:сохрани|запомни) (?:номер|код|артикул)[.]?', line):
            return None
    return 'root ::= [0-9]+'


def compact_question(system, current, lines):
    """Only pack ordinary Russian lookups with a requested short output."""
    from serve.russian import DEFAULT_CHAT
    if system != [dict(role='system', content=DEFAULT_CHAT)] or len(current)!=1:
        return None
    question = current[0]['content']
    if (set(current[0]) != {'role','content'} or len(question)>260 or
            not POINT.search(question) or not SHORT_FORMAT.search(question) or
            any(not line.startswith('П: ') or RULE.search(line) for line in lines) or
            any('<|' in text or '\x60' in text for text in [question,*lines])):
        return None
    # Keep every value and the order of revisions.
    texts = [line[3:] for line in lines]
    record = fact_record(question, texts)
    # For a formatted ID with significant zero padding, keep the literal
    # question and quotations. A single lost zero changes the identifier.
    if record and _LOOKUP.fullmatch(question.partition('?')[0]) and re.search(r'(?<!\d)0[0-9]', record):
        record = None
    if record:
        question = short_question(question, record)
        return [dict(role='system', content='Без Markdown.'),
                dict(role='user', content=record+'\n\n'+question)]
    quotes = '\n'.join(texts)
    return [dict(role='system',content='Цитаты. Новое важнее. Не гадай. Без Markdown.'),
            dict(role='user',content=quotes+'\n\n'+question)]


class HistorySearch:
    """Only one active conversation is indexed in memory. The digest detects edits."""
    def __init__(self):
        self.lock=threading.Lock()
        self.key=self.index=None
        self.version=0

    def forget(self,sid=None):
        with self.lock:
            self.version+=1
            if sid is None or self.key and self.key[0]==sid:
                self.key=self.index=None

    def get(self,sid,history):
        key=sid,fingerprint(history)
        with self.lock:
            if self.key==key:
                return self.index,True
            self.version+=1
            version=self.version
        index=Index(history)
        with self.lock:
            if self.version==version:
                self.key,self.index=key,index
        return index,False

    def apply(self,window,source,body,sid,info,preview):
        if not sid or len(sid)>256 or info['used']<MIN_TOKENS or info['estimated']:
            return False
        split=split_history(source)
        if not split:
            return False
        system,history,current=split
        if not preview:
            if not current:
                return False
            question=current[0]['content']
            if (len(question)>1200 or BROAD.search(question) or
                any('\x60\x60\x60' in m['content'] for m in history[-2:]) or
                any(len(str(m.get('content','')))>1200 for m in system)):
                return False
        start=time.perf_counter()
        try:
            index,hit=self.get(sid,history)
        except OverflowError:
            return False
        info.update(index_hit=hit,index_ms=round((time.perf_counter()-start)*1000,2))
        if preview:
            info['prefill']='indexed'
            return True
        lines=index.select(question)
        if not lines:
            return False
        focused=focused_quotes(question,lines) if SHORT_FORMAT.search(question) else lines
        compact=compact_question(system,current,focused)
        if compact:
            lines=focused
        prompt=compact or system+[dict(role='user',content=LABEL+'\n'.join(lines))]+current
        lookup = bool(compact and window.lookup_template and compact[0]['content']=='Без Markdown.'
                      and not any(k in body for k in ('chat_template_kwargs','tools','reasoning_effort',
                                                      'response_format','grammar','json_schema')))
        used=window.tokens(prompt,lookup=True) if lookup else window.tokens(prompt)
        if used>=info['used']*.80 or used>=window.capacity-48:
            return False
        info.update(compact=bool(compact),normal_tokens=info['used'],used=used,origin='retrieval',kept=0,excerpts=len(lines),
                    retrieval_ms=round((time.perf_counter()-start)*1000,2))
        if lookup:
            from serve.field_completion import plan_field
            window.field_plan = plan_field(question, lines, body)
            body['chat_template_kwargs'] = {'strata_lookup': True}
            info['lookup_template'] = True
        if compact and compact[0]['content']=='Без Markdown.':
            grammar = numeric_format(question, lines, body)
            if grammar:
                body['grammar'] = grammar
                info['numeric_format'] = True
        body['messages']=prompt
        return True
