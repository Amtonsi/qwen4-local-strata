import statistics,time,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64"))
from serve.context_window import Window
from serve.context_search import HistorySearch
def trial(n):
    messages=[]
    for i in range(n):
        messages.extend([dict(role='user',content=f'Поступление номер {i}. На складе проверены таблички и упаковки для следующей поставки номер {i}.'),dict(role='assistant',content=f'Отметил поступление {i}.')])
    messages.append(dict(role='user',content='Сделай сводку диалога'))
    values=[]
    for i in range(5):
        search=HistorySearch()
        t=time.perf_counter()
        changed=search.apply(Window(None,None),messages,dict(messages=messages),'a',dict(used=4500,estimated=False),False)
        values.append(round((time.perf_counter()-t)*1000,1))
        assert not changed
    print('turns',n,'index_built',search.index is not None,'median_ms',statistics.median(values),'all',values)
for n in (100,1000,3000):trial(n)
