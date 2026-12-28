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


PAIR='⟦по сообщениям '
PAIRS=re.compile(r'⟦по сообщениям ([0-9]{1,12})…([0-9]{1,12})⟧')
REPLY='⟦ответ на каждое⟧ '


def expand_history(rows):
    """Decode only an internally packed candidate. Never expand markers supplied by a client."""
    restored=[]
    i=0
    while i<len(rows):
        m=rows[i]
        text=m['content']
        match=PAIRS.search(text)
        if match:
            reply=rows[i+1]
            a,b=map(int,match.groups())
            if not 2<=b-a<256 or not reply['content'].startswith(REPLY):
                raise ValueError('Invalid packed run')
            for value in range(a,b+1):
                raw=text[:match.start()]+str(value)+text[match.end():]
                restored.append(dict(m,content=expand_lines(raw)))
                restored.append(dict(reply,content=reply['content'][len(REPLY):]))
            i+=2
        else:
            restored.append(dict(m,content=expand_lines(text)))
            i+=1
    return restored


def pair_end(rows,i):
    """A repeated user record with one increasing field and identical short replies."""
    def simple(j):
        return (j+1<len(rows) and rows[j]['role']=='user' and rows[j+1]['role']=='assistant'
                and all(set(m)=={'role','content'} for m in rows[j:j+2])
                and len(rows[j+1]['content'])<=100 and '\n' not in rows[j]['content']
                and MARK in rows[j]['content'])
    if not simple(i) or not simple(i+2):
        return
    start=rows[i]['content']
    other=rows[i+2]['content']
    # Only numbers outside the list of line values can index a series of turns.
    left,right=start.split(MARK,1)
    if not other.endswith(MARK+right):
        return
    fields=re.split('([0-9]+)',left)
    second=re.split('([0-9]+)',other.split(MARK,1)[0])
    if len(fields)!=len(second):
        return
    diff=[k for k,v in enumerate(fields) if v!=second[k]]
    if len(diff)!=1 or diff[0]%2!=1 or len(fields[diff[0]])>11:
        return
    k=diff[0]
    first=int(fields[k])
    prefix,suffix=''.join(fields[:k]),''.join(fields[k+1:])+MARK+right
    n=0
    while n<256 and simple(i+2*n):
        j=i+2*n
        if rows[j+1]!=rows[i+1] or rows[j]['content']!=prefix+str(first+n)+suffix:
            break
        n+=1
    if n>=3:
        return n,prefix+PAIR+str(first)+'…'+str(first+n-1)+'⟧'+suffix


def pack_history(history):
    if any(any(tag in m['content'] for tag in (MARK,PAIR,REPLY)) for m in history):
        return history
    rows=[dict(m,content=pack_lines(m['content'])) for m in history]
    if rows==history:
        return history
    result=[]
    i=0
    while i<len(rows):
        run=pair_end(rows,i)
        if run:
            n,text=run
            result.extend([dict(rows[i],content=text),
                           dict(rows[i+1],content=REPLY+rows[i+1]['content'])])
            i+=n*2
        else:
            result.append(rows[i])
            i+=1
    return result if expand_history(result)==history else history


def variants(history,question):
    yield 'full',history
    if not history:
        return
    if any(m['role'] not in ('user','assistant') for m in history):
        return
    packed=pack_history(history)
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


def fit(source,capacity,count,options,reason='',answer='',thinking=True,initial=False,packed=None):
    pos=0
    while pos<len(source)-1 and source[pos]['role'] in ('system','developer'):
        pos+=1
    fixed,history,task=source[:pos],source[pos:-1],source[-1]
    reserve=1 if initial else min(1024,capacity//8)
    if packed and (reason or answer) and len(reason)+len(answer)<=capacity*16:
        partial=dict(role='assistant',content=answer)
        if reason:
            partial['reasoning_content']=reason
        ms=packed+[partial]
        used=count(ms,options)
        if used<=capacity-reserve:
            return ms,used,'packed',True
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


def prepare(body,capacity,count,*,early=True):
    started=time.monotonic()
    source=body['messages']
    options=body['chat_template_kwargs']
    before=count(source,options)
    used,mode=before,'full'
    if early and before>=capacity*.70:
        pos=0
        while pos<len(source)-1 and source[pos]['role'] in ('system','developer'):
            pos+=1
        history=source[pos:-1]
        if history and all(m['role'] in ('user','assistant') for m in history):
            packed=pack_history(history)
            if packed!=history:
                candidate=source[:pos]+packed+source[-1:]
                size=count(candidate,options)
                if size<capacity and size<=before*.85:
                    body['messages'],used,mode=candidate,size,'packed'
    if used>=capacity:
        body['messages'],used,mode,_=fit(source,capacity,count,options,initial=True)
    end=sum(m['role'] in ('user','assistant') for m in source[:-1])
    covered=end if mode=='excerpts' else 0
    return dict(used=used,total=capacity,threshold=capacity,covered=covered,kept=end-covered,
                method=mode,changed=mode!='full',before=before,origin='turn',prepared=False,
                select_ms=0,background_ms=0,estimated=False,
                prepare_ms=round((time.monotonic()-started)*1000,2))


def checkpoint_prefix(history,fixed,task,options,count,limit):
    """Search user boundaries for a long, unchanged prefix.

    Packing can be non-monotone. Only use a measured, round-tripped fit.
    Missing a better boundary affects reuse, never which messages survive.
    """
    if any(tag in m['content'] for m in history for tag in (MARK,PAIR,REPLY)):
        return None
    cuts=[i for i,m in enumerate(history) if m['role']=='user']
    lo,hi=0,len(cuts)
    best=None
    while lo<hi:
        mid=(lo+hi)//2
        i=cuts[mid]
        tail=pack_history(history[i:])
        if tail==history[i:]:
            hi=mid
            continue
        prefix=fixed+history[:i]+tail+[task]
        size=count(prefix,options)
        if type(size) is not int or size<=0:
            raise ValueError('Invalid input count')
        if size>limit:
            hi=mid
            continue
        best=prefix,size,i
        lo=mid+1
    if best and expand_history(best[0][len(fixed):-1])==history:
        return best


def stage_resume(body,info,count,post,*,checkpoints=False):
    """Plan a reversible continuation or explicitly seed the older RAM cache."""
    room=info['total']-info['used']
    limit=body.get('max_tokens') or -1
    if (info['method']!='full' or not 0<room<=128 or type(limit) is not int
            or 0<limit<=room or body.get('reasoning_budget_tokens')==0):
        return None
    source=body['messages']
    pos=0
    while pos<len(source)-1 and source[pos]['role'] in ('system','developer'):
        pos+=1
    history=source[pos:-1]
    if not history or any(m['role'] not in ('user','assistant') for m in history):
        return None
    start=time.monotonic()
    options=body['chat_template_kwargs']
    try:
        if checkpoints:
            plan=checkpoint_prefix(history,source[:pos],source[-1],options,count,
                                   info['total']-room-1024)
            if not plan:
                return None
            prefix,size,kept=plan
            # Only the later usage event can tell us how many tokens
            # llama.cpp actually restored during the second part.
            info['staged']=dict(status='planned',strategy='checkpoint',input=size,
                                unchanged=kept,discarded=0,round_trip=True,
                                ms=round((time.monotonic()-start)*1000,2))
            return prefix
        packed=pack_history(history)
        if packed==history:
            return None
        prefix=source[:pos]+packed+source[-1:]
        size=count(prefix,options)
        # Avoid a second long prefill or a partial/truncated staging request.
        if not 0<size<=min(2048,info['total']-room-1024):
            return None
        # One sampled token is discarded. It is outside the cached prompt KV.
        result=post('/v1/chat/completions',dict(model=body['model'],messages=prefix,
                    chat_template_kwargs=options,reasoning_format='deepseek',temperature=0,
                    max_tokens=1,stream=False,cache_prompt=False))
        usage=result['usage']
        if usage['prompt_tokens']!=size or usage['completion_tokens']!=1:
            raise ValueError('Unexpected prefix length')
        info['staged']=dict(status='ready',input=size,discarded=1,
                            cached=usage.get('prompt_tokens_details',{}).get('cached_tokens',0),
                            ms=round((time.monotonic()-start)*1000,2))
        return prefix
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        info['staged']=dict(status='failed',ms=round((time.monotonic()-start)*1000,2))
        return None
