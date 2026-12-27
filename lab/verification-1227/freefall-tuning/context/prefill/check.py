import benchmark as m
from benchmark import time,urllib,json,sys
import uuid
def state():
    with urllib.request.urlopen(m.base+'health',timeout=4) as r:return json.load(r)['prefill']
def wait_for(early=0):
    t=time.monotonic()
    last=None
    while time.monotonic()-t<105:
        info=state()
        if info!=last:
            print(round(time.monotonic()-t,3),info,flush=True)
            last=info
        if info['stage'] in ('idle','ready','reused') or (early and info['tokens']>=early):return info['stage']
        time.sleep(.18)
    raise TimeoutError
def check(mode):
    live='live' in mode
    if live:m.base='http://127.0.0.1:18080/'
    ms=m.original()
    sid='check-pf-'+uuid.uuid4().hex
    if not live:
        m.call('api/library/chat',dict(id=sid,title='Измерение',messages=ms[:-1]),sid)
        time.sleep(.24)
    peek=ms[:-1] if 'open' in mode else ms[:-1]+[dict(role='user',content='Какой код проекта')]
    print(m.call('api/context',dict(model='local',messages=peek),sid))
    stage=wait_for(512 if 'early' in mode else 0)
    print(m.call('api/context',dict(model='local',messages=ms),sid))
    meta,text=m.stream(ms,sid)
    assert '714' in text and stage!='idle'
    print(state())
    if not live:
        ms.extend([dict(role='assistant',content=text),dict(role='user',content='Уточни номер проекта Маяк, только цифры.')])
        m.call('api/library/chat',dict(id=sid,title='Измерение',messages=ms[:-1]),sid)
        print(m.call('api/context',dict(model='local',messages=ms[:-1]),sid))
        wait_for()
        meta,text=m.stream(ms,sid)
        assert '714' in text
    print('PASS')
if __name__=='__main__':check(sys.argv[1])
