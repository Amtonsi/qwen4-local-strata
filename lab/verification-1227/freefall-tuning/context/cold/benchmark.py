import json,time,urllib.request,sqlite3,sys
from pathlib import Path
b=Path(__file__).parent
base='http://127.0.0.1:18085/'
def req(path,body,sid):
    q=urllib.request.Request(base+path,data=json.dumps(body,ensure_ascii=False).encode(),headers={'Content-Type':'application/json','X-Session-Id':sid})
    return urllib.request.urlopen(q,timeout=180)
def call(path,body,sid):
    with req(path,body,sid) as response:return json.load(response)
def stream(messages,sid,cache=True):
    t=time.perf_counter()
    with req('v1/chat/completions',dict(model='local',messages=messages,cache_prompt=cache,max_tokens=30,temperature=0,stream=True,stream_options={'include_usage':True}),sid) as r:
        meta=json.loads(r.headers['X-Strata-Context'])
        print('header',meta,flush=True)
        text='';first=None;timings={}
        for line in r:
            if line.startswith(b'data: [DONE]'):break
            if not line.startswith(b'data: '):continue
            ev=json.loads(line[6:])
            if ev.get('choices'):
                text+=(ev['choices'][0].get('delta',{}).get('content') or '')
                if first is None and text:first=time.perf_counter()-t
            if ev.get('timings'):timings=ev['timings']
        elapsed=time.perf_counter()-t
        print('reply',repr(text[:100]),'TTFT',round(first,3),'total',round(elapsed,3),'prompt_ms',timings.get('prompt_ms'),'prefill',timings.get('prompt_n'),'cached',timings.get('cache_n'),flush=True)
    global first_seen,cache_n,last_metrics
    last_metrics=dict(ttft=first,total=elapsed,cache_n=timings.get("cache_n"),prompt_ms=timings.get("prompt_ms"),prompt_n=timings.get("prompt_n"),lock_ms=meta.get("bridge_lock_ms"),prepare_ms=meta.get("prepare_ms"))
    first_seen=t+first
    cache_n=timings.get('cache_n')
    return meta,text
def original():
    ms=[]
    for i in range(20):
        content=('Важное решение: код проекта Маяк — 714. Сохрани номер.' if i==0 else 'Запись '+str(i)+'.')
        content+='\n'+(' Погода облачная. Изменений нет.'*50)
        ms.append(dict(role='user' if i%2==0 else 'assistant',content=content))
    ms.append(dict(role='user',content='Какой код проекта Маяк мы выбрали в начале? Ответь только числом.'))
    return ms
if __name__=='__main__':
    messages=original();sid=sys.argv[1]
    print('saved',call('api/library/chat',dict(id=sid,title='Проверка',messages=messages[:-1]),sid)['ok'],flush=True)
    time.sleep(.25)
    info=call('api/context',dict(model='local',messages=messages),sid)
    print('preview',info,flush=True)
    call('api/library/chat',dict(id=sid,title='Проверка',messages=messages),sid)
    meta,out=stream(messages,sid,False)
    assert '714' in out and meta['origin']=='background'
    assert call('api/library/read',{'id':sid},sid)['chat']['messages']==messages
    print('originals unchanged',len(messages),flush=True)
    print('persisted',call('api/context',dict(model='local',messages=messages),sid),flush=True)
    meta,out=stream(messages,sid)
    assert '714' in out and meta['origin']=='stored'
