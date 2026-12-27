import json, urllib.request, urllib.error, time, sys, pathlib, traceback
op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
root=pathlib.Path(__file__).parent
url='http://127.0.0.1:18080'
def call(path,b=None):
    request=urllib.request.Request(url+path, None if b is None else json.dumps(b).encode(),headers={'Content-Type':'application/json'})
    try:
        with op.open(request,timeout=210) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        raise ValueError(str(e.code)+' '+e.read().decode()[:450])
ids={'h3':'local:export-iq3_xxs:3798184e90aa','h2':'local:export-iq2_xs:c1b317276e58','g2':'local:qwen4-35b-a3b-gsq-rco-q2_k:2ad6980ed3c5'}
cases=[
('warm','Напиши только слово Готово.'),
('json','Заявка 54 закрыта, 31 открыта, 28 открыта, 14 закрыта. Верни только JSON с ключом open, значение — массив номеров открытых заявок по возрастанию. Без Markdown.'),
('math','На диске было свободно 70 ГиБ. Записали 3 файла по 8 ГиБ, удалили один из этих файлов, затем записали ещё 11 ГиБ. Сколько ГиБ осталось свободно? Только число.'),
('py','Что выведет Python? Ответь только строкой вывода.\na = [2, 3, 2, 6, 4]\nprint(sum(x*x for x in set(a) if x%2==0))'),
('ru','Исправь согласование, сохрани смысл. Верни только предложение без кавычек. «После обновления обе службы был остановлен.»'),
('sort','Даны строки aa, b, cc, a, bb, b. Удали дубли, отсортируй по длине, затем лексикографически и верни через запятую без пробелов. Только результат.'),
('state',[{'role':'user','content':'Код первой партии — ЛИПА-23, второй — КЛЁН-48.'},{'role':'assistant','content':'Принято.'},{'role':'user','content':'Уточнение: код первой теперь СОСНА-17. Верни только актуальные коды первой и второй партии через пробел.'}]),
('logic','Из трёх задач Б, В, А задача В должна выполняться после А, а Б — после В. Напиши только последовательность из трёх букв без пробелов.'),
('text','Объясни по-русски в двух коротких предложениях, чем резервная копия отличается от синхронизации.')]
def run(key):
    t=time.monotonic()
    print('load',key,flush=True)
    try: load=call('/api/models/load',{'model':ids[key]})
    except Exception as e: print(str(e),flush=True)
    for i in range(210):
        model=next(x for x in call('/api/models')['models'] if x['id']==ids[key])
        if model['current'] or model['error']: break
        time.sleep(1)
    print(model,flush=True)
    if not model['current']: return
    out={'key':key,'load_s':round(time.monotonic()-t,2),'model':model,'health':call('/health'),'results':[]}
    if not out['health']['loaded']: return
    for case,q in cases:
        start=time.monotonic()
        ans=call('/v1/chat/completions',{'messages':q if isinstance(q,list) else [{'role':'user','content':q}],'model':ids[key],'temperature':0,'max_tokens':96 if case=='text' else 48,'stream':False})
        r={'case':case,'s':round(time.monotonic()-start,2),'id':ans.get('model'),'usage':ans.get('usage'),'text':ans['choices'][0]['message']['content'],'finish':ans['choices'][0]['finish_reason']}
        print(case,r['s'],r['text'][:180],flush=True)
        out['results'].append(r)
        (root/(sys.argv[1]+'-'+key+'.json')).write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
if __name__=='__main__':
    for k in sys.argv[2:]:
        try: run(k)
        except Exception: traceback.print_exc()
