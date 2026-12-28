"""Replay the original seven synthetic tasks against a dedicated local server."""
import json
from pathlib import Path
import runpy
import urllib.request

EXPECTED = {'json':{'open':[28,31]}, 'math':'43', 'py':'56',
            'ru':'После обновления обе службы были остановлены.',
            'sort':'a,b,aa,bb,cc', 'state':'СОСНА-17 КЛЁН-48', 'logic':'АВБ'}


def check(rt, cool, key):
    source = Path(__file__).resolve().parents[1]/'lab/verification-1227/bench.py'
    rows = []
    for tag, q in runpy.run_path(str(source))['cases']:
        if tag not in EXPECTED:
            continue
        cool()
        messages = q if isinstance(q,list) else [dict(role='user',content=q)]
        data = dict(model=key, messages=rt.prepare_messages('local',messages), temperature=0,
                    seed=317, cache_prompt=False, stream=False, max_tokens=48)
        req = urllib.request.Request(rt.BASE+'/v1/chat/completions',json.dumps(data).encode(),
                                     {'Content-Type':'application/json'})
        with rt.HTTP.open(req,timeout=90) as r:
            choice = json.load(r)['choices'][0]
        value = choice['message']['content'].strip()
        if tag == 'json':
            try:
                value = json.loads(value)
            except ValueError:
                pass
        ok = choice['finish_reason']=='stop' and value==EXPECTED[tag]
        rows.append(dict(case=tag,correct=ok,output=value))
        print(tag,ok,flush=True)
    return rows
