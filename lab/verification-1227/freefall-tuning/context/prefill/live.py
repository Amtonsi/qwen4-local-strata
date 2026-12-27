import benchmark as m
from check import wait_for,state,uuid,time
import sys
m.base='http://127.0.0.1:18080/'
def health():
    with m.urllib.request.urlopen(m.base+'health') as r:
        return m.json.load(r)
def test():
    h=health()
    assert not h['busy'] and h['loaded'] and h['prefill']['stage']=='idle',h
    print(h['model_id'])
    sid='check-pf-'+uuid.uuid4().hex
    ms=[dict(role='user',content='Важное решение. Код проекта Вектор — 927. '+ ' один'*5850),dict(role='assistant',content='Принято.')]
    for i in range(6):
        ms.extend([dict(role='user',content=f'Подтверди получение строки {i}.'),dict(role='assistant',content='Принято.')])
    if 'long' in sys.argv:ms=m.original()[:-1]
    print(m.call('api/context',dict(model='local',messages=ms),sid))
    stage=wait_for()
    assert stage=='ready' and not health()['busy'] and health()['model_id']==h['model_id']
    if 'long' in sys.argv:
        q=m.original()[-1]
        answer='714'
    else:
        q=dict(role='user',content='Какой код проекта Вектор? Только число.')
        answer='927'
    ms.append(q)
    print(m.call('api/context',dict(model='local',messages=ms),sid))
    meta,text=m.stream(ms,sid)
    assert answer in text
    print('PASS')
if __name__=='__main__':test()
