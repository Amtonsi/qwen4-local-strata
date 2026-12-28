"""Real 8192-token integration check, using only generated history and anonymous counters."""
import argparse
import json
from pathlib import Path
import re
import sys
import time
import urllib.request
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64'))
from serve.russian import apply_russian
from serve.turn_window import pack_history,expand_history

HTTP=urllib.request.build_opener(urllib.request.ProxyHandler({}))
BRIDGE='http://127.0.0.1:18080'
ENGINE='http://127.0.0.1:18082'
OPTIONS={'enable_thinking':True,'reasoning_effort':'high'}
SIZE=8192


def rpc(path,body=None):
    data=json.dumps(body).encode() if body is not None else None
    req=urllib.request.Request(ENGINE+path,data,{'Content-Type':'application/json'})
    with HTTP.open(req,timeout=30) as response:
        return json.load(response)


def count(messages):
    return rpc('/v1/chat/completions/input_tokens',
               dict(messages=apply_russian(messages),chat_template_kwargs=OPTIONS))['input_tokens']


def fixture(room=31):
    rows=[]
    def turn(text):
        rows.extend([dict(role='user',content=text),dict(role='assistant',content='Принято.')])
    turn('Партия «Гранит». В ней ровно 17 коробок. Метка склада — СИРЕНЬ.')
    turn('Предварительно отбраковали 48 деталей. Итог будет уточнён.')
    for block in range(2):
        for j in range(14):
            turn('\n'.join(f'Журнал {block+1}-{j+1}-{k+1}. Сверили накладную, проверили печать и подпись диспетчера. Расхождений по документам нет.' for k in range(5)))
        if not block:
            turn('Для партии «Гранит» в каждой коробке лежит 23 детали. Метка цеха — ЯНТАРЬ.')
    turn('Исправление по партии «Гранит». Брак составил 31 деталь вместо 48. Метка получателя — ВЕРБА.')
    rows.append(dict(role='user',content='По партии «Гранит» рассчитай количество годных деталей. Умножь число коробок на число деталей в каждой и вычти окончательный брак. Проверь расчёт. Дай одну строку через пробел без пояснений. Сначала напиши три метки в порядке склад, цех, получатель, затем четыре числа в порядке коробки, деталей в каждой, окончательный брак, годные.'))
    target=SIZE-room
    # Fit through the real local tokenizer. Only the neutral journal varies.
    if count(rows)>target:
        raise RuntimeError('Unexpected tokenizer')
    journal=[i for i,m in enumerate(rows) if m['content'].startswith('Журнал ')]
    line_cost=round((count(rows)-count(rows[:4]+rows[6:]))/5)
    if line_cost<1:
        raise RuntimeError('Unexpected journal token count')
    added=[]
    for k in range(6,20):
        room_left=target-count(rows)
        if room_left<line_cost:
            break
        for i in journal[:max(1,room_left//line_cost)]:
            line=rows[i]['content'].splitlines()[0].replace('-1. ',f'-{k}. ')
            rows[i]['content']+='\n'+line
            added.append(i)
    while added and count(rows)>target:
        last=added.pop()
        rows[last]['content']=rows[last]['content'].rsplit('\n',1)[0]
    last=journal[0]
    for _ in range(3):
        line=rows[last]['content'].splitlines()[0].replace('-1. ','-99. ')
        trial=rows.copy()
        trial[last]=dict(role='user',content=rows[last]['content']+'\n'+line)
        if count(trial)>target:
            break
        rows=trial
        last+=2
    base=rows[6]['content']
    pad=0
    for _ in range(6):
        diff=target-count(rows)
        if not diff:
            break
        pad+=diff
        rows[6]['content']=base+' .'*pad
    if count(rows)!=target or not 0<=pad<=64:
        raise RuntimeError('Could not fit real template')
    return rows


def verify_answer(text):
    terms=re.findall(r'[^\W\d_]+|\d+',text.upper())
    return terms==['СИРЕНЬ','ЯНТАРЬ','ВЕРБА','17','23','31','360']


def run(rows,auto=False,split=0,reuse=False,stage=True,client=False):
    with HTTP.open(BRIDGE+'/health',timeout=5) as r:
        h=json.load(r)
    props=rpc('/props')
    if (h['busy'] or not h['loaded'] or h['model_id']!='qwen4-heretic'
            or h['max_context']!=SIZE or props['default_generation_settings']['n_ctx']!=SIZE):
        raise RuntimeError('Requires an idle Heretic server with an 8192-token slot')
    body=dict(messages=rows,model=h['model_id'],reasoning_effort='high',enable_thinking=True,
              stream=True,temperature=0,seed=317,cache_prompt=False,stream_options={'include_usage':True},
              max_tokens=1024,strata_full_window=not auto)
    if client:
        body.pop('cache_prompt')
    elif not auto and not split:
        body['strata_resume_cache']=stage
    if split:
        body.update(strata_segment_tokens=split,cache_prompt=reuse)
    n=count(rows)
    packed=pack_history(rows[:-1])
    restored=expand_history(packed)==rows[:-1]
    expected=count(packed+rows[-1:])
    req=urllib.request.Request(BRIDGE+'/v1/chat/completions',json.dumps(body).encode(),
        {'Content-Type':'application/json','X-Session-Id':'window-'+uuid.uuid4().hex})
    print('Sending',n,'input tokens, physical window',SIZE,flush=True)
    start=time.monotonic()
    last=None
    first=None
    gaps=[]
    replay=[]
    waiting=False
    ids=set()
    answer=''
    done=0
    reasons=[0]
    stops=[]
    switches=[]
    usage=[]
    with HTTP.open(req,timeout=900) as stream:
        headers_ms=round((time.monotonic()-start)*1000,2)
        info=json.loads(stream.headers['X-Strata-Context'])
        print('Headers ms',headers_ms,'plan',info.get('staged'),flush=True)
        for line in stream:
            if line.strip()==b'data: [DONE]':
                done+=1
            if not line.startswith(b'data: {'):
                continue
            event=json.loads(line[6:])
            if event.get('error'):
                raise RuntimeError(event['error']['message'])
            ids.add(event['id'])
            if 'strata_context' in event:
                waiting=True
                switches.append(event['strata_context'])
                reasons.append(0)
                print('Window change',switches[-1],flush=True)
            if event.get('timings'):
                replay=event['timings'].get('strata_resume',[])
            if event.get('usage'):
                usage.append(event['usage'])
            for choice in event.get('choices') or []:
                delta=choice.get('delta') or {}
                if delta.get('reasoning_content') or delta.get('content'):
                    now=time.monotonic()
                    if first is None:
                        first=round((now-start)*1000,2)
                    if waiting:
                        gaps.append(round((now-last)*1000,2) if last is not None else None)
                        waiting=False
                    last=now
                reasons[-1]+=len(delta.get('reasoning_content') or '')
                answer+=delta.get('content') or ''
                if choice.get('finish_reason'):
                    stops.append(choice['finish_reason'])
    return dict(headers_ms=headers_ms,prepare_ms=info.get('prepare_ms'),
                before_inference_ms=info.get('before_inference_ms'),
                staged=info.get('staged'),client=client,compute=h['compute'],model=h['model_id'],capacity=SIZE,round_trip=restored,measured_input=n,prepared_input=info['used'],
                auto=auto,split=split,reuse=reuse,replay=replay,packed_input=expected,method=info['method'],first_ms=first,resume_ms=gaps,reasoning_chars=reasons,switches=switches,usage=usage,done=done,ids=len(ids),
                finish=stops,correct=verify_answer(answer),seconds=round(time.monotonic()-start,3))


def passed(row):
    if row.get('split'):
        return (row['round_trip'] and row['correct'] and row['method']=='packed'
                and row['prepared_input']==row['packed_input']<row['measured_input']
                and row['switches'] and row['switches'][0]['thinking'] and all(row['reasoning_chars'][:2])
                and len(row['resume_ms'])==len(row['replay'])==len(row['switches'])
                and all(change['draft_exact'] for change in row['switches'])
                and row['done']==row['ids']==len(row['usage'])==1 and row['finish']==['stop'])
    if row.get('auto'):
        return (row['round_trip'] and row['correct'] and row['method']=='packed'
                and row['prepared_input']==row['packed_input']<row['measured_input']
                and not row['switches'] and all(row['reasoning_chars'])
                and row['done']==row['ids']==len(row['usage'])==1 and row['finish']==['stop']
                and row['usage'][0]['prompt_tokens']==row['packed_input']
                and row['usage'][0]['prompt_tokens_details']['cached_tokens']==0)
    if len(row['switches'])!=1 or len(row['usage'])!=1:
        return False
    change=row['switches'][0]
    usage=row['usage'][0]
    staged=row.get('staged')
    cached=0
    if staged and staged.get('strategy')=='checkpoint':
        if (staged['status']!='planned' or staged['discarded']!=0 or not staged['round_trip']
                or len(row['replay'])!=1 or row['replay'][0]['input']!=change['used']
                or not 0<row['replay'][0]['cached']<=staged['input']<=change['used']):
            return False
        cached=row['replay'][0]['cached']
    elif staged:
        cached=staged['input']
        if (staged.get('status')!='ready' or staged['cached']!=0
                or staged['input']!=row['packed_input'] or len(row['replay'])!=1
                or row['replay'][0]['cached']!=staged['input']
                or row['replay'][0]['input']!=change['used']):
            return False
    return (row['measured_input']==row['prepared_input']
            and change['generated']==SIZE-row['measured_input']
            and usage['prompt_tokens']==row['measured_input']+change['used']
            and usage['completion_tokens']>change['generated']
            and usage['prompt_tokens_details']['cached_tokens']==cached
            and change['thinking'] and change['occupied']==SIZE
            and row['round_trip'] and change['history_mode']=='packed'
            and change['draft_exact'] and change['used']<SIZE
            and change['previous_prompt']==row['measured_input']
            and change['cached']==0 and all(row['reasoning_chars'][:2])
            and row['done']==row['ids']==len(row['usage'])==1 and row['finish']==['stop']
            and row['correct'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=Path('window8192.local.json'))
    parser.add_argument('--room',type=int,default=31,choices=range(1,513),metavar='N')
    parser.add_argument('--max-prep-ms',type=float,help='Require all bridge preparation before this deadline')
    parser.add_argument('--max-gap-ms',type=float)
    parser.add_argument('--auto',action='store_true',help='Use normal early packing instead of forcing full first input')
    parser.add_argument('--split',type=int,default=0,help='Force short parts to test a growing prefix')
    parser.add_argument('--reuse',action='store_true',help='Allow native prompt cache for --split')
    parser.add_argument('--no-stage',action='store_true',help='Disable advance preparation for a cold control run')
    parser.add_argument('--client',action='store_true',help='Use the chat UI cache defaults with full input')
    args=parser.parse_args()
    if args.client and (args.auto or args.split or args.no_stage):
        parser.error('--client is a full-window test')
    if args.reuse and not args.split:
        parser.error('--reuse requires --split')
    result=run(fixture(args.room),args.auto or bool(args.split),args.split,args.reuse,not args.no_stage,args.client)
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(result)
    if not (args.auto or args.split or args.no_stage) and not result['staged']:
        raise SystemExit('Missing staged prefix')
    if args.max_prep_ms is not None and (not result['staged'] or
            result['before_inference_ms'] is None or
            max(result['before_inference_ms'],result['staged']['ms'])>=args.max_prep_ms):
        raise SystemExit('Preparation too slow or missing')
    if args.max_gap_ms is not None and (not result['resume_ms'] or any(gap is None or gap>=args.max_gap_ms for gap in result['resume_ms'])):
        raise SystemExit('Resume too slow')
    if not passed(result):
        raise SystemExit('Physical context test failed')
