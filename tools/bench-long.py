"""Cold prompt benchmark through Strata with synthetic chat histories."""
import argparse
import json
from pathlib import Path
import statistics
import sys
import time
import uuid
import urllib.request
import math
import re

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64'),
                str(ROOT/'lab/verification-1227/freefall-tuning/context/cold')]
from benchmark import original
from check import diverse
from serve.context_prefill import gpu_temperature

HTTP=urllib.request.build_opener(urllib.request.ProxyHandler({}))

def examples():
    jobs={'mayak':(original(),'714'),
          'box':(diverse()+[dict(role='user',content='Какая ячейка у заказа Север? Ответь только обозначением.')],'б-93'),
          'date':(diverse()+[dict(role='user',content='Когда в итоге встреча по Авроре? Только дата и время.')],'date')}
    for tag in ('move','code'):
        rows=[]
        facts=({3:'Встреча по проекту Кедр назначена на среду в 14:00.',6:'Переносим на четверг в 16:00.'}
               if tag=='move' else {3:'Код проекта Маяк — 714.',6:'Исправление: 927 вместо 714.',16:'Поправка: 681 вместо 927.',19:'Исправление: 114 вместо 715.'})
        for i in range(36):
            msg=facts.get(i,f'Запись {i+1}. Проверяем состав документов и печатные копии, сверяем количество отправлений. Ничего нового.')
            rows.extend([dict(role='user',content=msg),dict(role='assistant',content='Принято.')])
        q='Во сколько в итоге встреча по Кедру? Только время.' if tag=='move' else 'Какой код проекта Маяк теперь? Ответь только числом.'
        jobs[tag]=(rows+[dict(role='user',content=q)],'16:00' if tag=='move' else '681')
    return jobs

def correct(tag,text):
    clean=text.strip().casefold().rstrip('.!').strip()
    if tag=='date':
        return bool(re.fullmatch(r'(?:четверг,?\s+)?13\s+мая(?:\s+\d{4}(?:\s+года)?)?[,]?\s+(?:в\s+)?16:00(?:\s+(?:мск|по москве))?',clean))
    return clean==examples()[tag][1]

def cool():
    for _ in range(55):
        temp=gpu_temperature()
        if temp is None:raise RuntimeError('No temperature sensor')
        if temp<=69:return temp
        time.sleep(1)
    raise RuntimeError('GPU cooldown timeout')

def ask(url,key,tag,ms,*,warm_session=None,expected=None,chat_control=False):
    data=dict(messages=ms,model=key,stream=True,temperature=0,max_tokens=24,
              stream_options=dict(include_usage=True),cache_prompt=bool(warm_session),seed=317)
    if chat_control:
        # An explicit sampling option requests the ordinary chat path at temperature zero.
        data['top_p']=1.0
    req=urllib.request.Request(url+'/v1/chat/completions',json.dumps(data,ensure_ascii=False).encode(),
        {'Content-Type':'application/json','X-Session-Id':warm_session or 'bench-'+uuid.uuid4().hex})
    answer=''; first=None; timing={}; finish=None; done=False
    start=time.perf_counter()
    with HTTP.open(req,timeout=180) as r:
        info=json.loads(r.headers.get('X-Strata-Context','{}'))
        for line in r:
            if line.strip()==b'data: [DONE]':
                done=True
                continue
            if not line.startswith(b'data: {'):continue
            event=json.loads(line[6:])
            if event.get('error'):raise RuntimeError(event['error'])
            if event.get('choices'):
                finish=event['choices'][0].get('finish_reason') or finish
                answer+=event['choices'][0]['delta'].get('content') or ''
                if first is None and answer.strip():first=time.perf_counter()-start
            if event.get('timings'):timing=event['timings']
    end=time.perf_counter()-start
    if first is None or 'cache_n' not in timing or (not warm_session and timing['cache_n']!=0):
        raise RuntimeError('No text, unknown cache size or unexpected cache hit')
    result=dict(case=tag,ttft_s=round(first,4),total_s=round(end,6),
        finish=finish,done=done,generated=timing.get('predicted_n'),decode_ms=timing.get('predicted_ms'),
        draft=timing.get('draft_n'),accepted=timing.get('draft_n_accepted'),
        field=info.get('field',False),fallback=info.get('field_fallback',False),tokens=timing['prompt_n'],
        cached=timing['cache_n'],prompt_ms=timing['prompt_ms'],source_tokens=info.get('before'),
        origin=info.get('origin'),index_hit=info.get('index_hit'),answer=answer,
        correct=correct(tag,answer) if expected is None else answer.strip().rstrip('.!')==expected,
        compact=info.get('compact',False),numeric_format=info.get('numeric_format',False),
        prepare_ms=info.get('prepare_ms'),
        lookup_template=info.get('lookup_template',False),
        retrieval_ms=info.get('retrieval_ms'),after_c=gpu_temperature())
    print(tag,result['ttft_s'],result['total_s'],finish,done,result['tokens'],result['correct'],repr(answer),flush=True)
    return result

def complete(row):
    return (row.get('finish')=='stop' and row.get('done') is True
            and (row.get('generated') or 0)>0)

def meets_target(rows):
    return len(rows)==15 and all(
        complete(r) and r['correct'] and r['cached']==0 and r['index_hit'] is False
        and r['origin']=='retrieval' and 0 < r['total_s'] < 1 for r in rows)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repeat',type=int,default=3)
    parser.add_argument('--output',type=Path,default=Path('long.local.json'))
    parser.add_argument('--unloaded',action='store_true',help='Measure one request including loading an already unloaded model')
    parser.add_argument('--warm',action='store_true',help='Check active slot reuse on a growing conversation')
    parser.add_argument('--strict',action='store_true',help='Require all 15 cold prompts correct with first visible text below one second')
    parser.add_argument('--strict-total',action='store_true',help='Require all 15 complete, correct and below one second including SSE termination')
    parser.add_argument('--interval',type=float,default=0,help='Minimum seconds between request starts, outside the request timer')
    parser.add_argument('--port',type=int,default=18080)
    args=parser.parse_args()
    if (args.strict or args.strict_total) and (args.repeat!=3 or args.warm or args.unloaded):
        parser.error('--strict requires the complete cold prompt series')
    if not 0<=args.interval<=300 or (args.interval and (args.warm or args.unloaded)):
        parser.error('--interval requires a cold series and 0 to 300 seconds')
    if args.repeat<1:parser.error('positive repeat required')
    url='http://127.0.0.1:'+str(args.port)
    def health():
        with HTTP.open(url+'/health',timeout=5) as r:return json.load(r)
    h=health()
    key=h['model_id']
    plan=h.get('compute','stock')
    rows=[]
    jobs=examples()
    if args.warm:
        if args.unloaded or h['busy'] or not h['loaded']:
            parser.error('--warm requires an idle, loaded model')
        sid='bench-'+uuid.uuid4().hex
        # Replaying the exact input after generation would require rewinding
        # a recurrent model. Use a real continuation with the first reply.
        chat=[dict(role='user',content='Заказ Север лежит в ячейке Б-93. Какая это ячейка? Ответь только обозначением.')]
        cool()
        rows.append(ask(url,key,'box',chat,warm_session=sid))
        chat.extend([dict(role='assistant',content=rows[0]['answer']),
                     dict(role='user',content='Повтори ячейку заказа Север. Только обозначение.')])
        cool()
        rows.append(ask(url,key,'box',chat,warm_session=sid))
        args.output.write_text(json.dumps(dict(model=key,compute=plan,requests=rows),ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        if not all(r['correct'] for r in rows) or rows[1]['cached']<=0:
            raise SystemExit('Warm prefix was not reused or answer mismatch')
        return
    if args.unloaded:
        if h['busy'] or h['loaded'] or h['status']!='unloaded':
            raise RuntimeError('First unload the idle model in Strata')
        cool()
        row=ask(url,key,'mayak',jobs['mayak'][0])
        h=health()
        if not h['loaded'] or h['model_id']!=key or row['index_hit'] is not False or row['origin']!='retrieval':
            raise RuntimeError('Unexpected cold load')
        args.output.write_text(json.dumps(dict(model=key,compute=h.get('compute','stock'),
            includes_model_load=True,request=row),ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        if not row['correct']:raise SystemExit('Answer mismatch')
        return
    last_start=None
    for i in range(args.repeat):
        tags=list(jobs)
        shift=i%len(tags)
        for tag in tags[shift:]+tags[:shift]:
            if args.interval and last_start is not None:
                time.sleep(max(0,last_start+args.interval-time.perf_counter()))
            before_c=cool()
            h=health()
            if h['busy'] or not h['loaded'] or h['model_id']!=key or h.get('compute','stock')!=plan:raise RuntimeError('Select a loaded, idle model')
            now=time.perf_counter()
            row=ask(url,key,tag,jobs[tag][0])
            row.update(before_c=before_c,spacing_s=round(now-last_start,4) if last_start is not None else None)
            last_start=now
            if row['origin']!='retrieval' or row['index_hit'] is not False:raise RuntimeError('Unexpected context path')
            rows.append(row)
            values=sorted(x['ttft_s'] for x in rows)
            totals=sorted(x['total_s'] for x in rows)
            result=dict(model=key,compute=plan,n=len(rows),correct=sum(x['correct'] for x in rows),
                full_under_1s=sum(t<1 for t in totals),total_median_s=statistics.median(totals),
                total_max_s=totals[-1],finished=sum(complete(x) for x in rows),
                under_1s=sum(t<1 for t in values),median_s=round(statistics.median(values),4),
                p95_s=values[math.ceil(.95*len(values))-1])
            args.output.write_text(json.dumps(dict(summary=result,min_interval_s=args.interval,startup_probe=h.get('startup_probe'),
                requests=rows),ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(result)
    if result['correct']!=len(rows):raise SystemExit('Answer mismatch')
    if args.strict_total and not meets_target(rows):
        raise SystemExit('Complete cold response target missed')
    if args.strict and (len(rows)!=15 or result['under_1s']!=15):
        raise SystemExit('Cold prompt target missed')
if __name__=='__main__':main()
