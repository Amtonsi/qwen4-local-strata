import sys,time,json,urllib.request,urllib.error,sqlite3
from pathlib import Path
z=Path(__file__).parent
def api(path,obj,sid='trial-01'):
    q=urllib.request.Request('http://127.0.0.1:18085/'+path,data=json.dumps(obj).encode(),headers={'Content-Type':'application/json','X-Session-Id':sid})
    try:
        with urllib.request.urlopen(q,timeout=320) as r:
            if 'X-Strata-Context' in r.headers:print('header',r.headers['X-Strata-Context'],flush=True)
            return json.load(r)
    except urllib.error.HTTPError as e:
        print(e,e.read(500),flush=True);raise
if __name__=='__main__':
    sid='trial-01'
    messages=[]
    for i in range(20):
        content=('Важное решение: код проекта Маяк — 714. Сохрани номер.' if i==0 else 'Запись '+str(i)+'.')
        content+='\n'+(' Погода облачная. Изменений нет.'*50)
        messages.append(dict(role='user' if i%2==0 else 'assistant',content=content))
    messages.append(dict(role='user',content='Какой код проекта Маяк мы выбрали в начале? Ответь только числом.'))
    body=dict(model='local',messages=messages,max_tokens=20,temperature=0,stream=False)
    info=api('api/context',body)
    if info['used']<8300:
        for m in messages[:-1]:m['content']+=' Без изменений.'*24
        info=api('api/context',body)
    print('before',info,flush=True)
    api('api/library/chat',dict(id=sid,title='Проверка 714',messages=messages))
    t=time.time()
    result=api('v1/chat/completions',body)
    reply=result['choices'][0]['message']['content']
    print('reply',reply,'elapsed',round(time.time()-t,1),flush=True)
    after=api('api/context',body)
    print('after',after,flush=True)
    stored=api('api/library/read',{'id':sid})['chat']['messages']
    assert stored==messages
    print('originals',len(stored),'unchanged',flush=True)
    with sqlite3.connect(z/'test-library.sqlite3') as db:
        r=db.execute('SELECT covered,note,method FROM context_notes WHERE chat_id=?',(sid,)).fetchone()
        print('note',str(r)[:460],flush=True)
    assert after['used']<5735 and '714' in reply and r and '714' in r[1]
