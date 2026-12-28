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
    # Same speaker, original order. Preserve numbers, corrections and question verbatim.
    quotes = '\n'.join(line[3:] for line in lines)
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
        used=window.tokens(prompt)
        if used>=info['used']*.80 or used>=window.capacity-48:
            return False
        info.update(compact=bool(compact),normal_tokens=info['used'],used=used,origin='retrieval',kept=0,excerpts=len(lines),
                    retrieval_ms=round((time.perf_counter()-start)*1000,2))
        body['messages']=prompt
        return True
