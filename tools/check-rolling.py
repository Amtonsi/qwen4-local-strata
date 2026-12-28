"""Exercise real streaming continuation. Store counts and verdicts only, never reasoning."""
import argparse
import json
from pathlib import Path
import re
import runpy
import urllib.request
import uuid

bench=runpy.run_path(str(Path(__file__).with_name('bench-long.py')))


def request(prompt, effort, segment, maximum):
    url='http://127.0.0.1:18080'
    bench['cool']()
    with bench['HTTP'].open(url+'/health',timeout=5) as response:
        status=json.load(response)
    if not status['loaded'] or status['busy'] or status['model_id']!='qwen4-heretic':
        raise RuntimeError('Requires idle Heretic')
    data=dict(model=status['model_id'],messages=[dict(role='user',content=prompt)],
              stream=True,stream_options={'include_usage':True},temperature=0,seed=317,
              reasoning_effort=effort,max_tokens=maximum,cache_prompt=False,
              strata_segment_tokens=segment)
    req=urllib.request.Request(url+'/v1/chat/completions',json.dumps(data).encode(),
            {'Content-Type':'application/json','X-Session-Id':'check-'+uuid.uuid4().hex})
    answer=''
    reasoning=0
    stops=[]
    done=0
    rolls=[]
    ids=set()
    usage=[]
    with bench['HTTP'].open(req,timeout=300) as stream:
        for line in stream:
            if line.strip()==b'data: [DONE]':
                done+=1
                continue
            if not line.startswith(b'data: {'):
                continue
            event=json.loads(line[6:])
            if event.get('error'):
                raise RuntimeError(event['error'].get('message','stream error'))
            ids.add(event['id'])
            if event.get('usage'):
                usage.append(event['usage']['completion_tokens'])
            if event.get('strata_context'):
                rolls.append(event['strata_context'])
            for ch in event.get('choices') or []:
                delta=ch.get('delta',{})
                answer+=delta.get('content') or ''
                reasoning+=len(delta.get('reasoning_content') or '')
                if ch.get('finish_reason'):
                    stops.append(ch['finish_reason'])
    assert done==len(stops)==len(ids)==len(usage)==1 and 0<usage[0]<=maximum
    row=dict(model=status['model_id'],effort=effort,segment=segment,maximum=maximum,
             output_tokens=usage[0],reasoning_chars=reasoning,finish=stops[0],done=done,
             ids=len(ids),usage_events=len(usage),compressions=rolls)
    return row,answer


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=Path('rolling.local.json'))
    args=parser.parse_args()
    rows=[]
    for name,question,effort,segment,limit in [
        ('reason','В коробке 13 рядов по 17 деталей. Из них 9 бракованных. Сколько годных деталей? Ответь только числом.','high',16,192),
        ('answer','Напиши по порядку числа от 1 до 20 через пробел, без пояснений.','none',24,120),
        ('cap','Напиши по порядку числа от 1 до 100 через пробел, без пояснений.','none',24,36)]:
        row,text=request(question,effort,segment,limit)
        if name=='reason':
            ok=(row['reasoning_chars']>0 and any(x['thinking'] for x in row['compressions'])
                 and text.strip().rstrip('.')=='212' and row['finish']=='stop')
        elif name=='answer':
            ok=bool(row['compressions'] and re.findall(r'\d+',text)==list(map(str,range(1,21)))
                    and row['finish']=='stop')
        else:
            ok=bool(row['compressions'] and row['output_tokens']==limit and row['finish']=='length')
        rows.append(dict(row,case=name,correct=ok))
        args.output.write_text(json.dumps(rows,indent=2)+'\n',encoding='utf8')
        print(name,ok,row['output_tokens'],row['finish'],len(row['compressions']),flush=True)
    if not all(row['correct'] for row in rows):
        raise SystemExit('Continuation check failed')


if __name__=='__main__':
    main()
