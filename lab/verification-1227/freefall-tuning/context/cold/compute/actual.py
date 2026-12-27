import sys,time,subprocess,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent.parent))
import benchmark as m
from check import diverse
from serve.context_prefill import gpu_temperature
from serve.shared_runtime import HTTP
import uuid
m.base='http://127.0.0.1:18080/'
def health():
    with HTTP.open(m.base+'health',timeout=3) as r:return json.load(r)
def cool():
    for _ in range(35):
        if gpu_temperature()<=69:return
        time.sleep(1)
    raise RuntimeError("cooldown")
def run(key,tests):
    h=health()
    assert not h['busy'] and h['model_id']==key
    if not h['loaded']:
        tick=time.monotonic()
        m.call('api/models/load',dict(model=key),'')
        print('load',key,round(time.monotonic()-tick,3),flush=True)
    jobs={'mayak':m.original(),'box':diverse()+[dict(role='user',content='Какая ячейка у заказа Север? Ответь только обозначением.')],
          'ok':[dict(role='user',content='Ответь одним словом: Готово')],
          'date':diverse()+[dict(role='user',content='Когда в итоге встреча по Авроре? Только дата и время.')],
          'math':[dict(role='user',content='Сколько будет 17 + 24? Только число.')],
          'gen':[dict(role='user',content='Перечисли 10 причин беречь лес. Дай нумерованный список.')]}
    for tag in tests:
        cool()
        h=health()
        assert not h['busy'] and h['loaded'] and h['model_id']==key
        print('TEST',tag,'gpu',gpu_temperature(),flush=True)
        meta,text=m.stream(jobs[tag],'compute-'+uuid.uuid4().hex,False)
        print('after',gpu_temperature(),flush=True)
        assert m.cache_n==0
        assert dict(mayak='714',box='93',date='16',ok='готово',math='41',gen='').get(tag,'') in text.casefold()
    print('PASS',flush=True)
if __name__=='__main__':run(sys.argv[1],sys.argv[2:])
