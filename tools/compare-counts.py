"""Compare exact prompt counts of the two llama-server paths; no generation."""
import argparse
import json
from pathlib import Path
import runpy
import statistics
import time
import urllib.request

bench = runpy.run_path(str(Path(__file__).with_name('bench-long.py')))
from serve.russian import apply_russian


def post(path, data):
    req = urllib.request.Request('http://127.0.0.1:18082'+path,
        json.dumps(data, ensure_ascii=False).encode(), {'Content-Type':'application/json'})
    with bench['HTTP'].open(req, timeout=20) as r:
        return json.load(r)


def measure(messages, direct):
    start = time.perf_counter()
    if direct:
        count = post('/v1/chat/completions/input_tokens', {'messages':messages})['input_tokens']
    else:
        prompt = post('/apply-template', {'messages':messages})['prompt']
        count = len(post('/tokenize', dict(content=prompt, parse_special=True, add_special=False))['tokens'])
    return count, round((time.perf_counter()-start)*1000, 3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('counts.local.json'))
    args = parser.parse_args()
    rows = []
    for name, (messages, _) in bench['examples']().items():
        source = apply_russian(messages)
        samples = {False:[], True:[]}
        totals = set()
        for i in range(6):
            for direct in ((False,True) if i % 2 == 0 else (True,False)):
                count, elapsed = measure(source, direct)
                totals.add(count)
                samples[direct].append(elapsed)
        if len(totals)!=1:
            raise RuntimeError('Count mismatch for '+name)
        rows.append(dict(case=name, tokens=totals.pop(), original_ms=samples[False],
                         direct_ms=samples[True]))
        print(name, rows[-1]['tokens'], *(round(statistics.median(v),3) for v in samples.values()))
    args.output.write_text(json.dumps(rows, indent=2)+'\n',encoding='utf8')


if __name__ == '__main__':
    main()
