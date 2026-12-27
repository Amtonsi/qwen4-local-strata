import benchmark as m
import uuid,urllib.request,json,time
m.base='http://127.0.0.1:18080/'
def health():
    with urllib.request.urlopen(m.base+'health') as r:
        return json.load(r)
def run(key):
    assert not health()['busy']
    assert m.call('api/models/load',dict(model=key),'')['ok']
    h=health()
    print(key,h['model_id'],h['loaded'],h['mtp'])
    assert h['model_id']==key and h['loaded']
    sid='check-bg-'+uuid.uuid4().hex
    ms=[dict(role='user',content='Важное решение. Код проекта Вектор — 927. '+ ' один'*5850),dict(role='assistant',content='Принято.')]
    for i in range(6):
        ms.extend([dict(role='user',content=f'Подтверди получение строки {i}.'),dict(role='assistant',content='Принято.')])
    ms.append(dict(role='user',content='Какой код проекта Вектор? Только число.'))
    body=dict(model='local',messages=ms)
    print('start',m.call('api/context',body,sid))
    time.sleep(.23)
    print('ready',m.call('api/context',body,sid))
    meta,text=m.stream(ms,sid,False)
    assert '927' in text and meta['origin']=='background'
    meta,text=m.stream(ms,'',False)
    assert '927' in text and meta['origin']=='immediate'
    print('PASS',key)
if __name__=='__main__':
    try:run('qwen4-heretic')
    finally:run('qwen4-standard')
