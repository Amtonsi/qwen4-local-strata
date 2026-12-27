import benchmark as m
from check import diverse,uuid,time
m.base='http://127.0.0.1:18080/'
sid='cold-'+uuid.uuid4().hex
ms=diverse()
ms[32]['content']=ms[32]['content'].replace('Б-93','К-47')
ms.append(dict(role='user',content='В какой ячейке находится заказ Север? Напиши только обозначение.'))
meta,out=m.stream(ms,sid)
assert meta['origin']=='retrieval' and meta['index_hit']==False and '47' in out
print('PASS, no preview')
