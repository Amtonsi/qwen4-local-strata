import json,sys,subprocess,os,time,urllib.request,shlex
from pathlib import Path
from unittest.mock import patch
from serve import shared_runtime as rt
d=Path(__file__).parent
def api(port,path,b=None):
    req=urllib.request.Request('http://127.0.0.1:'+str(port)+path,data=json.dumps(b).encode() if b!=None else None,headers={'Content-Type':'application/json'})
    with rt.HTTP.open(req,timeout=140) as r:return json.load(r)
def gpu():
    return [int(x) for x in subprocess.check_output(['nvidia-smi','--query-gpu=temperature.gpu,memory.used','--format=csv,noheader,nounits']).decode().strip().split(',')]
def cool():
    if gpu()[0]>=72:
        for i in range(30):
            time.sleep(2)
            if gpu()[0]<68:return
        raise RuntimeError("cooling")
def text(port,key,tag,q,n):
    data=dict(model=key,messages=[dict(role='user',content=q)],temperature=0,seed=317,max_tokens=n,stream=False,cache_prompt=False)
    start=time.perf_counter()
    r=api(port,'/v1/chat/completions',data)
    t=r['timings']
    return dict(task=tag,seconds=round(time.perf_counter()-start,3),tokens=r['usage']['completion_tokens'],prompt=r['usage']['prompt_tokens'],pp=round(t['prompt_per_second'],2),tg=round(t['predicted_per_second'],2),timings=t,content=r['choices'][0]['message']['content'])
work=[('rus','Объясни разницу между синхронизацией и резервным копированием по-русски. Приведи 5 конкретных примеров и опиши особенности каждого из них.',96),('code','Напиши на Python функцию summarize(values) для подсчёта среднего, медианы и размаха. Добавь тесты. Начни с кода.',96),('read','\n'.join(f'Запись {i}. Сервер работает, ошибок нет.' for i in range(23))+'\nВыведи только номер последней записи.',10)]
mtp='--spec-type draft-mtp --spec-draft-n-max 1 -ctkd q4_0 -ctvd q4_0 --spec-draft-n-ubatch 128'
cases={'base':'','mtp':mtp,'mtp2':mtp.replace('max 1','max 2'),'t8':'-t 8','t10':'-t 10','t4':'-t 4','t5':'-t 5','cache':'--moe-cache-mib 320 --moe-cache-cpu-share 0.95','cpu':'--moe-cache-cpu-share 1.0','ngram':'--spec-type ngram-simple --spec-ngram-simple-size-n 4 --spec-ngram-simple-size-m 6','q8':'-ctk q8_0 -ctv q8_0'}
def run():
 h=api(18080,'/health')
 assert not h['busy'] and h['loaded']
 initial=h['model_id']
 rt.PORT=18084
 rt.BASE='http://127.0.0.1:18084'
 rt.CHOICE=d/'bench-active.txt'
 eng=rt.SharedEngine()
 orig=subprocess.Popen
 def launch(args,*a,**kw):
    nonlocal launched
    launched=True
    if '--moe-cache-mib' not in args:raise OSError('fallback disabled for test')
    for flag,value in zip(flags[::2],flags[1::2]):
        if flag in args:args[args.index(flag)+1]=value
        else:args.extend([flag,value])
    return orig(args,*a,**kw)
 api(18080,'/api/models/unload',dict(model=initial))
 try:
    for item in sys.argv[1:]:
        abbr,variant,label=item.split(':')
        key='qwen4-'+dict(s='standard',h='heretic')[abbr]
        flags=shlex.split(cases[variant])
        launched=False
        name=abbr+'-'+variant+'-'+label
        rt.LOG=d/(name+'.log')
        if api(18080,'/health')['loaded']:break
        cool()
        try:
            with patch.object(rt.subprocess,'Popen',launch):eng.load(key)
            text(18084,key,'warm','Ответь только словом «Старт».',6)
            print(name,gpu(),flush=True)
            for tag,q,n in work:
                cool()
                if api(18080,'/health')['loaded']:return
                r=text(18084,key,tag,q,n)
                r.update(gpu=gpu(),name=name,config=flags)
                with (d/'results.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(r,ensure_ascii=False)+'\n')
                print(tag,r['tg'],r['tokens'],r['pp'],r['seconds'],r['gpu'],repr(r['content'][:14]),flush=True)
        except Exception as e:print(name,str(e)[:160],flush=True)
        finally:eng.stop()
 finally:
    if not api(18080,'/health')['loaded']:api(18080,'/api/models/load',dict(model=initial))
if __name__=='__main__':run()
