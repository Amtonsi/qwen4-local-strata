import ctypes,json,sys,time,subprocess,urllib.request,os
from pathlib import Path
from unittest.mock import patch
from serve import shared_runtime as rt
from serve.context_search import Index, LABEL
folder=Path(__file__).parent
sys.path.insert(0,str(folder.parent))
from benchmark import original
from check import diverse
def memory():
    buf=(ctypes.c_ulonglong*8)()
    buf[0]=64
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(buf)): raise OSError()
    return [buf[i]//2**20 for i in [2,4]]
def gpu():
    res=subprocess.check_output(['nvidia-smi','--query-gpu=temperature.gpu,memory.used,pcie.link.gen.current,pcie.link.width.current','--format=csv,noheader,nounits'],creationflags=subprocess.CREATE_NO_WINDOW)
    return [int(x) for x in res.decode().strip().split(',')]
def cool():
    temp=gpu()[0]
    if temp>=71:
        for _ in range(40):
            time.sleep(1)
            if gpu()[0]<=66:return
        raise RuntimeError('GPU hot')
def req(port,path,data=None):
    request=urllib.request.Request(f'http://127.0.0.1:{port}'+path,data=json.dumps(data).encode() if data else None,headers={'Content-Type':'application/json'})
    return rt.HTTP.open(request,timeout=210)
def call(path,data=None):
    with req(18080,path,data) as r:return json.load(r)
def source(ms,q):
    lines=Index(ms).select(q)
    return rt.prepare_messages('local',[dict(role='user',content=LABEL+'\n'.join(lines)),dict(role='user',content=q)])
ms=original()
work={'mayak':source(ms[:-1],ms[-1]['content']),
      'ok':rt.prepare_messages('local',[dict(role='user',content='Ответь одним словом: Готово')]),
      'box':source(diverse(),'Какая ячейка у заказа Север? Ответь только обозначением.'),
      'date':source(diverse(),'Когда в итоге встреча по Авроре? Только дата и время.'),
      'tiny':[dict(role='user',content='Сколько будет 9+6? Только число.')],
      'gen':rt.prepare_messages('local',[dict(role='user',content='Перечисли 10 причин беречь лес. Дай нумерованный список.')])}
for label in ('ok','box','mayak','gen','date'):
    compact = [dict(msg) for msg in work[label]]
    compact[0]['content']='Отвечай на русском, если не просят иначе. Важнее последние реплики. Не выдумывай, указывай сомнения. Соблюдай формат, точный ответ без Markdown.'
    if len(compact)>2:compact[1]['content']=compact[1]['content'].replace(LABEL,'Цитаты чата (П — пользователь, А — ИИ):\n')
    work['short'+label]=compact
work['next']=work['shortmayak']+[dict(role='assistant',content='714'),dict(role='user',content='Как называется этот проект? Только слово.')]
def bench(name,key,tag,port):
    cool()
    data=dict(model=key,messages=work[tag.split('_')[0]],temperature=0,cache_prompt=tag.endswith('_warm'),max_tokens=48 if tag=='gen' else 16,stream=True,seed=317,stream_options=dict(include_usage=True))
    timer=time.perf_counter()
    out='';ttft=None;tm={}
    with req(port,'/v1/chat/completions',data) as response:
        for line in response:
            if not line.startswith(b'data: {'):continue
            ev=json.loads(line[6:])
            if ev.get('choices'):
                out+=ev['choices'][0]['delta'].get('content') or ''
                if out and ttft is None:ttft=time.perf_counter()-timer
            if 'timings' in ev:tm=ev['timings']
    result=dict(case=name,model=key,test=tag,ttft=round(ttft,3),end=round(time.perf_counter()-timer,3),prompt=tm['prompt_n'],cached=tm['cache_n'],pms=round(tm['prompt_ms']),tps=round(tm['predicted_per_second'],2),gpu=gpu(),ram=memory(),out=out[:46])
    print(json.dumps(result,ensure_ascii=False),flush=True)
    if not tag.endswith('_warm'):assert not tm['cache_n']
    if result['ram'][0]<1400:raise RuntimeError('low memory')
def run():
    h=call('/health')
    if h['busy'] or not h['loaded'] or h['prefill']['stage'] not in ('idle','ready','reused'):raise RuntimeError(h)
    key=h['model_id']
    rt.PORT=18083
    rt.BASE='http://127.0.0.1:18083'
    rt.CHOICE=folder/'bench-choice.txt'
    eng=rt.SharedEngine()
    orig=subprocess.Popen
    def launch(args,*a,**kw):
        if '--spec-type' not in args:raise OSError('skip auto fallback for experiment')
        for opt,value in changes.items():
            if opt in args:args[args.index(opt)+1]=str(value)
            else:args.extend([opt,str(value)])
        if 'warm' in parts:args.remove('--no-warmup')
        if 'noop' in parts:args.append('--no-op-offload')
        if 'nomtp' in parts:args=args[:args.index('--spec-type')]
        return orig(args,*a,**kw)
    if key!=os.getenv('EXPECTED','qwen4-heretic'):raise RuntimeError('user changed model')
    assert call('/api/models/unload',dict(model=key))['ok']
    try:
        for name in sys.argv[1:]:
            if call('/health')['loaded'] or (folder/'pause').exists():break
            cool()
            parts=name.split('-')
            changes={}
            for part in parts:
                if part in ('mmap','none','auto','dio'):changes['--load-mode']=part
                if part=='cp0':changes['--ctx-checkpoints']=0
                if part=='cpu':changes['--moe-cache-cpu-share']=1
                if part=='gpu':changes['--moe-cache-cpu-share']=0
                if part.startswith('tb'):changes['-tb']=int(part[2:])
                if part.startswith('ub'):changes['--ubatch-size']=int(part[2:])
                if part=='nocache':changes['--moe-cache-mib']=0
                if part=='draft':changes['--spec-draft-n-ubatch']=256
                if part=='fa':changes['--flash-attn']='on'
            mem=memory()
            print('testing',name,'memory',mem,'gpu',gpu(),flush=True)
            if 'auto' in parts and mem[0]<16500:
                print('skip: low memory',flush=True);continue
            if ('none' in parts or 'dio' in parts) and (mem[0]<17300 or mem[1]<18000):
                print('skip due to host memory',flush=True);continue
            rt.LOG=folder/(name+'.log')
            try:
                tick=time.perf_counter()
                with patch.object(rt.subprocess,'Popen',launch):eng.load(key)
                print('loaded',name,round(time.perf_counter()-tick,2),memory(),gpu(),flush=True)
                for tag in os.getenv('TESTS','mayak ok box mayak').split():
                    if call('/health')['loaded'] or (folder/'pause').exists():return
                    bench(name,key,tag,rt.PORT)
            except Exception as exc:print('FAIL',name,str(exc)[:140],flush=True)
            finally:
                eng.stop()
                time.sleep(.7)
    finally:
        h=call('/health')
        if not h['loaded'] and h['model_id']==key and not h['busy']:
            print('restoring',key,flush=True)
            print(call('/api/models/load',dict(model=key)),flush=True)
if __name__=='__main__':run()
