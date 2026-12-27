import json,time,urllib.request,sys
from serve import shared_runtime as rt
def call(path,**kw):
    req=urllib.request.Request(rt.BASE+path,data=json.dumps(kw).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=65) as r:return json.load(r)
def timed(path,**kw):
    t=time.monotonic()
    r=call(path,**kw)
    print(path,round(time.monotonic()-t,3),str(r.get('content',''))[:10],r.get('tokens_predicted'),r.get('timings'),flush=True)
    return r
if __name__=='__main__':
    ms=[dict(role='user',content='Код проекта Гамма 927. '+' один'*615),dict(role='assistant',content='Принято.'),dict(role='user',content='Какой код проекта Гамма? Ответь одним числом.')]
    full=rt.prepare_messages('local',ms)
    prompt=call('/apply-template',messages=full)['prompt']
    prefix=prompt.rsplit(ms[-1]['content'],1)[0]
    print(repr(prompt[-130:]),len(prefix),flush=True)
    tokens=call('/tokenize',content=prefix,parse_special=True,add_special=False)['tokens']
    print(len(tokens))
    for size in (512,len(tokens)):
        timed('/completion',prompt=tokens[:size],n_predict=0,cache_prompt=True,temperature=0)
    timed('/v1/chat/completions',messages=full,model='qwen4-standard',cache_prompt=True,max_tokens=6,temperature=0)
    full[-1]['content']='Верни номер проекта Гамма. Ответь одним числом.'
    timed('/v1/chat/completions',messages=full,model='qwen4-standard',cache_prompt=True,max_tokens=6,temperature=0)
