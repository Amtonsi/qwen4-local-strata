import benchmark as m
import time,uuid,sys,json,urllib.request
from serve.context_search import Index
def diverse():
    ms=[]
    for i in range(38):
        text=f'Шаг {i+1}. Для участка {i*2} подготовлены три печатных экземпляра. Проверим расход материалов, список отправлений и отметки на складе. '
        if i==4:text+='Встреча по проекту Аврора в среду 12 мая в 10:00.'
        if i==16:text+='Для заказа Север выделили ячейку Б-93. Отправляем документы в Вологду.'
        if i==23:text+='Переносим встречу по Авроре на четверг 13 мая в 16:00 по Москве.'
        if i==28:text+='Заказ Восток находится в ячейке А-52.'
        if i==35:text+='Встреча по проекту Олимп пройдёт 17 мая в 11:00.'
        ms.extend([dict(role='user',content=text),dict(role='assistant',content=f'Участок {i*2} отмечен. Накладная {400+i} направлена в архив учёта по внутренней почте.')])
    return ms
def test(ms,q,expected,live=False):
    sid='cold-'+uuid.uuid4().hex
    h=json.load(urllib.request.urlopen(m.base+'health'))
    print(h['model_id'],h['prefill'])
    assert h['loaded'] and not h['busy']
    if not live:
        m.call('api/library/chat',dict(id=sid,title='Холодный запуск',messages=ms),sid)
    print('matches',Index(ms).select(q))
    start=time.perf_counter()
    status=m.call('api/context',dict(model='local',messages=ms),sid)
    print('open',round(time.perf_counter()-start,3),status)
    assert status['prefill']=='indexed'
    meta,out=m.stream(ms+[dict(role='user',content=q)],sid,False)
    print('open-to-first',round(m.first_seen-start,3),'open-to-end',round(time.perf_counter()-start,3),flush=True)
    if not live:assert m.call('api/library/read',{'id':sid},sid)['chat']['messages']==ms
    assert meta.get('origin')=='retrieval' and m.cache_n==0
    assert all(x in out.casefold().replace('–','-').replace('‑','-') for x in expected),out
    print('PASS')
if __name__=='__main__':
    live='live' in sys.argv
    if live:m.base='http://127.0.0.1:18080/'
    if 'mayak' in sys.argv:
        a=m.original()
        test(a[:-1],a[-1]['content'],['714'],live)
    if 'date' in sys.argv:
        test(diverse(),'Когда в итоге встреча по Авроре? Только дата и время.',['13','16'],live)
    if 'box' in sys.argv:
        test(diverse(),'Какая ячейка у заказа Север? Ответь только обозначением.',['б-93'],live)
