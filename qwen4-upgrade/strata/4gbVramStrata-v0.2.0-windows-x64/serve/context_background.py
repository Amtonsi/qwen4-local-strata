"""CPU-only extractive checkpoints. No inference, tokenization or network in the worker."""
from collections import Counter, OrderedDict
import logging
import math
import re
import threading
import time

from serve.context_window import Window, fingerprint, plain

FACT = re.compile(r'(?i)\b(?:важн\w*|номер\w*|код\w*|имя|проект\w*|дат\w+|адрес\w*|назван\w*|называ\w*|запомн\w*|цель|услови\w*|решил\w*|решени\w*|договор\w*|утверд\w*|выбр\w*|вместо|исправ\w*|отмен\w*|теперь|долж\w*|огранич\w*|запрет\w*|нельзя|не\s+\w+|задач\w*|остал\w*|нужно|обязат\w*|сделать|todo|must|never|remember|decision|project|constraint|instead|changed|deadline|name|code)\b')
VALUE = re.compile(r'\d|[A-Za-z]:[\\/]|[/\\][\w.-]+[/\\]|https?://|[«»]|[A-ZА-ЯЁ]{2,}')
WORDS = re.compile(r'[\w-]{3,}',re.UNICODE)
SPLIT = re.compile(r'(?<=[.!?])\s+|[\r\n]+')
LOG = logging.getLogger(__name__)


def sample(text, size):
    if len(text)<=size:
        return text
    n=size//2
    return text[:n]+'\n…\n'+text[-n:]


def extract(old, messages, *, quick=False, budget=1700):
    """Select short quotations; favor explicit constraints, identifiers and revisions."""
    docs=[]
    if old:
        docs.append(('Сводка',old))
    limit=48 if quick else 240
    if len(messages)>limit:
        messages=messages[:4]+messages[-(limit-4):]
    per=max(500,min(16000,(24000 if quick else 180000)//max(1,len(messages))))
    for m in messages:
        docs.append(('П' if m['role']=='user' else 'А',sample(plain(m),per)))
    rows={}
    freq=Counter()
    for i,(who,text) in enumerate(docs):
        for j,line in enumerate(SPLIT.split(text)):
            s=' '.join(line.split())
            if not s or s=='…':
                continue
            for k in range(0,len(s),320):
                part=s[k:k+320]
                key=part.casefold()
                if key in rows:
                    continue
                words=set(WORDS.findall(key))
                freq.update(words)
                rows[key]=(i,who,part,words,j==0 and k==0)
    scored=[]
    for index,(i,who,part,words,first) in enumerate(rows.values()):
        score=(6 if who=='П' else 0)+(8 if who=='Сводка' else 0)
        score+=min(26,10*len(FACT.findall(part)))+8*bool(VALUE.search(part))
        score+=5*(i==0 and first)+4*first+8*i/max(1,len(docs))
        if words and not quick:
            score+=sum(math.log((len(rows)+1)/freq[w]) for w in words)/len(words)
        if len(part)<8 and not VALUE.search(part):
            score-=5
        line=part if who=='Сводка' else who+': '+part
        scored.append((score,index,line))
    picked=[]
    for score,index,line in sorted(scored,reverse=True):
        if len(line)+1<=budget:
            picked.append((index,line))
            budget-=len(line)+1
        if budget<5:
            break
    return '\n'.join(line for _,line in sorted(picked)) or '[нет текста]'


class Background:
    """One bounded queue and a small memory-only cache, scoped to the current library."""
    def __init__(self,db,build=extract):
        self.db=db
        self.build=build
        self.guard=threading.Condition()
        self.pending=OrderedDict()
        self.ready=OrderedDict()
        self.counts=OrderedDict()
        self.current=None
        self.cancelled=False
        self.stopping=False
        self.worker=threading.Thread(target=self.run,name='strata-context',daemon=True)
        self.worker.start()

    def submit(self,sid,history=None):
        # On save only the ID is queued. Never send drafts to the worker.
        if not sid or len(sid)>256:
            return
        with self.guard:
            if self.stopping:
                return
            if history is not None and len(history)>5000:
                return
            self.pending[sid]=history
            self.pending.move_to_end(sid)
            if len(self.pending)>24:
                self.pending.popitem(last=False)
            self.guard.notify_all()

    def forget(self,sid):
        with self.guard:
            self.pending.pop(sid,None)
            self.ready.pop(sid,None)
            for key in list(self.counts):
                if key[0][0]==sid:
                    self.counts.pop(key,None)
            if self.current==sid:
                self.cancelled=True

    def count_for(self,key):
        with self.guard:
            return self.counts.get(key)

    def remember(self,key,value):
        # No text in this cache, only counts keyed by profile, chat and exact digest.
        with self.guard:
            self.counts[key]=value
            if len(self.counts)>256:
                self.counts.popitem(last=False)

    def get(self,sid,cut,digest):
        with self.guard:
            return self.ready.get(sid,{}).get((cut,digest))

    def run(self):
        while True:
            with self.guard:
                self.guard.wait_for(lambda:self.stopping or self.pending)
                if self.stopping:
                    return
                sid,history=self.pending.popitem(last=False)
                self.current=sid
                self.cancelled=False
            try:
                self.build_candidates(sid,history)
            except Exception as exc:
                LOG.warning('Context preparation failed (%s); immediate excerpts available',type(exc).__name__)
            finally:
                with self.guard:
                    self.current=None
                    self.guard.notify_all()

    def build_candidates(self,sid,history):
        begin=time.perf_counter()
        if history is None:
            chat=self.db.get_chat(sid)
            if not chat:
                return
            items=chat['messages']
            if not items or items[-1].get('state')=='streaming':
                return
            # Attachments have their final wire form in the meter request.
            if any(m.get('attachments') for m in items):
                return
            history=[dict(role=m['role'],content=m['content']) for m in items]
            if history[-1]['role']=='user':
                history.pop()
        if not history:
            return
        covered,old,_=Window(self.db,None).read(sid,history)
        end=len(history)
        # Prepare 12/10/8 message tails up front, and shorter tails for big turns.
        cuts=[i for i in range(max(covered+1,end-12),end+1)
              if i==end or history[i]['role']=='user']
        for cut in cuts:
            key=(cut,fingerprint(history[:cut]))
            with self.guard:
                if self.cancelled or self.stopping:
                    return
                if key in self.ready.get(sid,{}):
                    continue
            note=self.build(old,history[covered:cut])
            elapsed=round((time.perf_counter()-begin)*1000,2)
            with self.guard:
                if self.cancelled or self.stopping:
                    return
                cache=self.ready.setdefault(sid,OrderedDict())
                cache[key]=(note,elapsed)
                self.ready.move_to_end(sid)
                if len(cache)>16:
                    cache.popitem(last=False)
                if len(self.ready)>32:
                    self.ready.popitem(last=False)
            time.sleep(.002)

    def close(self):
        with self.guard:
            self.stopping=True
            self.pending.clear()
            self.ready.clear()
            self.counts.clear()
            self.guard.notify_all()
        self.worker.join(2)
