import os,sys,subprocess,urllib.request,time,json
from pathlib import Path
from unittest.mock import patch
from serve import shared_runtime as rt
d=Path(__file__).parent
def call(port,path,obj=None):
    req=urllib.request.Request(f'http://127.0.0.1:{port}'+path,data=json.dumps(obj).encode() if obj is not None else None,headers={'Content-Type':'application/json'})
    with rt.HTTP.open(req,timeout=100) as r:return json.load(r)
p=call(18080,'/health')
assert p['loaded'] and not p['busy']
key=p['model_id']
rt.PORT=18083
rt.BASE='http://127.0.0.1:18083'
rt.CHOICE=d/'benchmark-choice.txt'
orig=subprocess.Popen
def start(args,*a,**kw):
    for arg,value in changes.items():
        if arg in args:args[args.index(arg)+1]=str(value)
        else:args.extend([arg,str(value)])
    return orig(args,*a,**kw)
def ask(prompt,n):
    b=dict(model=key,messages=[dict(role='user',content=prompt)],temperature=0,seed=17,max_tokens=n,cache_prompt=False,stream=False)
    r=call(18083,'/v1/chat/completions',b)
    t=r['timings']
    return [round(t[i],2) for i in ('prompt_per_second','predicted_per_second','prompt_ms','predicted_ms')]+[r['choices'][0]['message']['content']]
cases=[('baseline',{}),('balanced',{'-t':6,'-tb':8,'--batch-size':512,'--ubatch-size':256}),('batch',{'-t':5,'-tb':10,'--batch-size':512,'--ubatch-size':512}),('ram',{'-t':6,'-tb':10,'--batch-size':512,'--ubatch-size':512,'--moe-cache-mib':256,'--moe-cache-cpu-share':0.85}),('ngram',{'-t':4,'-tb':6,'--batch-size':512,'--ubatch-size':256,'--spec-type':'ngram-mod'})]
params=cases[3][1]
cases=[("retry",params),("cache384",{**params,"--moe-cache-mib":384,"--moe-cache-cpu-share":.65}),("cache256",{**params,"--moe-cache-cpu-share":.55}),("baseline2",{})]
engine=rt.SharedEngine()
call(18080,'/api/models/unload',dict(model=key))
try:
 for name,changes in cases:
    if call(18080,'/health')['loaded']: break
    try:
        rt.LOG=d/(name+'-bench.log')
        with patch.object(rt.subprocess,'Popen',start):engine.load(key)
        ask('Ответь одним словом Готово.',4)
        print(name,subprocess.check_output(['nvidia-smi','--query-gpu=memory.used,temperature.gpu','--format=csv,noheader']).decode().strip(),flush=True)
        for tag,prompt,n in [('long','\n'.join(f'Запись {i}. Сервер работает, ошибок нет.' for i in range(22))+'\nВыведи только номер последней записи.',8),('gen','Напиши список из 15 советов для подготовки к поездке в горы. Нумеруй каждый пункт.',64),('json','Удали дубли и отсортируй по возрастанию 7,4,3,7,6,4. Верни только JSON-массив.',24)]:
            print(name,tag,json.dumps(ask(prompt,n),ensure_ascii=False),flush=True)
    except Exception as exc:print(name,repr(exc),flush=True)
    finally:engine.stop()
finally:
    call(18080,'/api/models/load',dict(model=key))
