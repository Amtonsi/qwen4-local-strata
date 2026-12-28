"""Fit a streamed turn to the actual Qwen template without editing stored messages."""
from itertools import groupby
import re
import time

from serve.context_background import extract
from serve.context_search import Index
from serve.context_window import PREFIX

MARK='⟦по порядку '
RUN=re.compile(r'⟦по порядку ([0-9]+(?:,[0-9]+)+)⟧')


def expand_lines(text):
    rows=[]
    for line in text.split('\n'):
        match=RUN.search(line)
        if match:
            rows.extend(line[:match.start()]+v+line[match.end():] for v in match[1].split(','))
        else:
            rows.append(line)
    return '\n'.join(rows)


def pack_lines(text):
    """Factor one varying decimal field in adjacent records, retaining exact spelling."""
    if MARK in text or text.count('\n')<2:
        return text
    result=[]
    for _,group in groupby(text.split('\n'),lambda row: re.sub('[0-9]+','#',row)):
        rows=list(group)
        if len(rows)>=3:
            fields=[re.split('([0-9]+)',row) for row in rows]
            different=[i for i,col in enumerate(zip(*fields)) if len(set(col))>1]
            if len(different)==1 and different[0]%2 and all(len(f)==len(fields[0]) for f in fields):
                i=different[0]
                values=','.join(f[i] for f in fields)
                fields[0][i]=MARK+values+'⟧'
                packed=''.join(fields[0])
                if len(packed)<sum(map(len,rows)):
                    result.append(packed)
                    continue
        result.extend(rows)
    packed='\n'.join(result)
    return packed if expand_lines(packed)==text else text


def variants(history,question):
    yield 'full',history
    if not history:
        return
    if any(m['role'] not in ('user','assistant') for m in history):
        return
    packed=[dict(m,content=pack_lines(m['content'])) for m in history]
    if packed!=history:
        yield 'packed',packed
    # Rank across the original turns, including the middle and later corrections.
    try:
        quotes=Index(history).select(question)
    except OverflowError:
        quotes=[]
    for size in (6000,2400,800,240):
        selected='\n'.join(quotes)
        if len(selected)>size//2:
            selected=selected[:size//4]+'\n…\n'+selected[-size//4:]
        note=extract('',history,budget=size-len(selected))
        yield 'excerpts',[dict(role='user',content=PREFIX+selected+'\n'+note)]


def drafts(reason,answer,thinking):
    """Keep both assistant fields when the boundary falls inside a visible answer."""
    yield reason,answer
    if len(reason)>2304:
        note=extract('',[dict(role='assistant',content=reason[:-2304])],budget=1050)
        yield note+'\n…\n'+reason[-2304:],answer
    for keep in (1024,384,96):
        yield reason[-keep:],answer[-keep:]
    if not thinking and answer:
        yield '',answer[-96:]


def fit(source,capacity,count,options,reason='',answer='',thinking=True,initial=False):
    pos=0
    while pos<len(source)-1 and source[pos]['role'] in ('system','developer'):
        pos+=1
    fixed,history,task=source[:pos],source[pos:-1],source[-1]
    reserve=1 if initial else min(1024,capacity//8)
    candidates=list(dict.fromkeys(drafts(reason,answer,thinking)))
    best=small=None
    for mode,context in variants(history,task['content']):
        if best and mode=='excerpts':
            break
        for r,a in candidates:
            if len(r)+len(a)>capacity*16:
                continue
            ms=fixed+context+[task]
            if r or a:
                partial=dict(role='assistant',content=a)
                if r:
                    partial['reasoning_content']=r
                ms.append(partial)
            used=count(ms,options)
            exact=(r,a)==(reason,answer)
            candidate=ms,used,mode,exact
            if used>capacity-reserve:
                # A long immutable task can leave less than the preferred reserve.
                if used<=capacity-128 and (small is None or (exact and not small[3])):
                    small=candidate
                continue
            if exact:
                return candidate
            if best is None:
                best=candidate
            break
    if best or small:
        return best or small
    raise ValueError('Не хватает места для задачи и продолжения. Разделите исходное сообщение.')


def prepare(body,capacity,count):
    started=time.monotonic()
    source=body['messages']
    options=body['chat_template_kwargs']
    before=count(source,options)
    used,mode=before,'full'
    if before>=capacity:
        body['messages'],used,mode,_=fit(source,capacity,count,options,initial=True)
    end=sum(m['role'] in ('user','assistant') for m in source[:-1])
    covered=end if mode=='excerpts' else 0
    return dict(used=used,total=capacity,threshold=capacity,covered=covered,kept=end-covered,
                method=mode,changed=mode!='full',before=before,origin='turn',prepared=False,
                select_ms=0,background_ms=0,estimated=False,
                prepare_ms=round((time.monotonic()-started)*1000,2))
