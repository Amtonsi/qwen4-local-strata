"""Optional Karpathy microgpt experiment. Only a fixed synthetic alphabet is used."""
import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import random
import runpy
import tempfile
import time
import urllib.request

URL=('https://gist.githubusercontent.com/karpathy/8627fe009c40f57531cb18360106ce95/'
     'raw/14fb038816c7aae0bb9342c2dbf1a51dd134a5ff/microgpt.py')
SHA='d47d88c2fd432c8ebdc1048beab7f7eb64ea7e0e664e11b812d72a6d95ebccee'


def load_model(source,steps):
    if hashlib.sha256(source).hexdigest()!=SHA:
        raise ValueError('Unrecognized microgpt.py revision')
    # Bound the original training loop. Only our temporary copy is edited.
    code=source.decode('utf8').replace('num_steps = 1000 ',f'num_steps = {steps} ',1)
    old=Path.cwd()
    state=random.getstate()
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'microgpt.py'
        path.write_text(code,encoding='utf8')
        (path.parent/'input.txt').write_text('abc123\nabc456\nabc789\nabc000\n',encoding='ascii')
        try:
            os.chdir(tmp)
            with contextlib.redirect_stdout(io.StringIO()):
                return runpy.run_path(str(path))
        finally:
            random.setstate(state)
            os.chdir(old)


def experiment(model):
    def evaluate(text,saved=None):
        ids=[model['BOS']]+[model['uchars'].index(c) for c in text]
        if len(ids)>model['block_size']:
            raise ValueError('Context overflow')
        n=0
        if saved:
            previous,keys,values=saved
            # Always evaluate the last position, even for an identical prompt.
            while n<min(len(previous),len(ids)-1) and previous[n]==ids[n]:
                n+=1
            keys,values=([layer[:n] for layer in bank] for bank in (keys,values))
        else:
            keys,values=([[] for _ in range(model['n_layer'])] for _ in range(2))
        start=time.perf_counter()
        for i in range(n,len(ids)):
            logits=model['gpt'](ids[i],i,keys,values)
        ms=round((time.perf_counter()-start)*1000,3)
        return [x.data for x in logits],(ids,keys,values),n,ms

    _,cache,_,_=evaluate('abc123456789')
    rows=[]
    for case,text in [('append','abc12345678900'),('replace','abc12345600'),('edit','a123456789')]:
        expected,_,_,cold=evaluate(text)
        got,_,used,warm=evaluate(text,cache)
        if got!=expected:
            raise RuntimeError('Prefix reuse changed output')
        rows.append(dict(case=case,tokens=len(text)+1,reused=used,full_ms=cold,
                         resume_ms=warm,identical_logits=True))
    return dict(source=URL,sha256=SHA,steps=model['num_steps'],block_size=model['block_size'],
                vocab_size=model['vocab_size'],parameters=len(model['params']),rows=rows)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    choice=parser.add_mutually_exclusive_group(required=True)
    choice.add_argument('--source',type=Path,help='Previously downloaded original microgpt.py')
    choice.add_argument('--fetch',action='store_true',help='Download only the pinned original from GitHub')
    parser.add_argument('--steps',type=int,default=8,choices=range(1,1001),metavar='N')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if args.fetch:
        with urllib.request.urlopen(URL,timeout=30) as response:
            source=response.read(65536)
    else:
        source=args.source.read_bytes()
    result=experiment(load_model(source,args.steps))
    if args.output:
        args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(result)


if __name__=='__main__':
    main()
