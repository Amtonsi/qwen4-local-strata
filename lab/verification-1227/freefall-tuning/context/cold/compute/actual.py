import sys,time,subprocess,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent.parent))
import benchmark as m
from check import diverse
from serve.context_prefill import gpu_temperature
from serve.shared_runtime import HTTP
import uuid,re,statistics,math,argparse
m.base='http://127.0.0.1:18080/'
def health():
    with HTTP.open(m.base+'health',timeout=3) as r:return json.load(r)
def cool():
    for _ in range(35):
        temp=gpu_temperature()
        if temp is None:raise RuntimeError("GPU temperature unavailable")
        if temp<=69:return
        time.sleep(1)
    raise RuntimeError("cooldown")
def summary(values):
    values=sorted(values)
    return dict(n=len(values),median=round(statistics.median(values),4),
                p95=round(values[math.ceil(len(values)*.95)-1],4))

def run(key,tests,repeat=1,output=None):
    results=[]
    load=None
    h=health()
    assert not h['busy'] and h['model_id']==key
    if not h['loaded']:
        tick=time.monotonic()
        m.call('api/models/load',dict(model=key),'')
        load=round(time.monotonic()-tick,3)
        print('load',key,load,flush=True)
    jobs={'mayak':m.original(),'box':diverse()+[dict(role='user',content='Какая ячейка у заказа Север? Ответь только обозначением.')],
          'ok':[dict(role='user',content='Ответь одним словом: Готово')],
          'date':diverse()+[dict(role='user',content='Когда в итоге встреча по Авроре? Только дата и время.')],
          'math':[dict(role='user',content='Сколько будет 17 + 24? Только число.')],
          'gen':[dict(role='user',content='Перечисли 10 причин беречь лес. Дай нумерованный список.')]}
    for tag in list(tests)*repeat:
        cool()
        h=health()
        assert not h['busy'] and h['loaded'] and h['model_id']==key
        print('TEST',tag,'gpu',gpu_temperature(),flush=True)
        meta,text=m.stream(jobs[tag],'compute-'+uuid.uuid4().hex,False)
        after=gpu_temperature()
        print('after',after,flush=True)
        assert m.cache_n==0
        answer=text.strip().casefold().rstrip('.!').strip()
        exact={'mayak':'714','box':'б-93','math':'41','ok':'готово'}
        if tag in exact:
            valid=answer==exact[tag]
        elif tag=='date':
            valid=bool(re.search(r'\b13\s+мая\b',answer) and re.search(r'\b16:00\b',answer))
        elif tag=='gen':
            valid=bool(re.match(r'^1[.)]\s+\S',answer))
        else:
            raise ValueError(tag)
        if not valid:
            raise AssertionError(f"{tag}: unexpected answer {answer!r}")
        results.append(dict(test=tag,after_c=after,**m.last_metrics))
    report=dict(profile=key,load_s=load,requests=results,
                ttft_s={tag:summary([r['ttft'] for r in results if r['test']==tag]) for tag in tests})
    print(json.dumps(report['ttft_s']),flush=True)
    if output:
        Path(output).write_text(json.dumps(report,indent=2)+"\n",encoding='utf8')
    print('PASS',flush=True)
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('model')
    parser.add_argument('tests',nargs='+')
    parser.add_argument('--repeat',type=int,default=1)
    parser.add_argument('--output')
    args=parser.parse_args()
    if args.repeat<1:parser.error('repeat must be positive')
    run(args.model,args.tests,args.repeat,args.output)
