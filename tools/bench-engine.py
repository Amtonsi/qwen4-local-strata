"""Compare Heretic prefill profiles in isolation. The main model must be unloaded."""
import argparse
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import time
from unittest.mock import patch

bench = runpy.run_path(str(Path(__file__).with_name('bench-long.py')))
from serve import shared_runtime as rt
from serve.context_search import Index, LABEL, compact_question
from serve.gpu_monitor import sample
from serve.russian import DEFAULT_CHAT

# cache MiB, CPU fraction of misses, CUDA minimum batch, CPU layers, active experts
PROFILES = {
    'old': (256, .85, 32, None, 8),
    'gpu': (640, 0, 1, None, 8),
    'mixed': (640, .5, 1, None, 8),
    'host': (512, .95, 32, None, 8),
    'hybrid': (512, .85, 1, None, 8),
    'bright': (1024, 0, 1, None, 8),
    'duo': (1024, .85, 32, None, 8),
    'resident': (256, .85, 32, 39, 8),
    'head': (512, .85, 32, 40, 8),
    'k4': (256, .85, 32, 39, 4),
    'k6': (256, .85, 32, 39, 6),
}


def prompt(messages, kind):
    question = messages[-1]['content']
    lines = Index(messages[:-1]).select(question)
    system = [dict(role='system', content=DEFAULT_CHAT)]
    if kind == 'full':
        return system + [dict(role='user', content=LABEL+'\n'.join(lines)), messages[-1]]
    quotes = '\n'.join(line[3:] for line in lines)
    if kind == 'unformatted':
        return [dict(role='user', content='Цитаты (новое важнее):\n'+quotes+'\n\n'+question)]
    if kind == 'short':
        return [dict(role='system', content='Цитаты. Новое важнее. Не гадай.'),
                dict(role='user', content=quotes+'\n\n'+question)]
    return compact_question(system, messages[-1:], lines)


def measure(name, folder, jobs):
    cache, share, batch, layers, experts = PROFILES[name]
    # Instrument only this Python process, never change the user's preferences.
    original = subprocess.Popen

    def start(args, *a, **kw):
        if '--spec-type' not in args:
            raise OSError('Trial failed, refuse to measure fallback')
        for opt, val in [('--moe-cache-mib', cache), ('--moe-cache-cpu-share', share)]:
            args[args.index(opt)+1] = str(val)
        if layers:
            i = args.index('--cpu-moe')
            args[i:i+1] = ['--n-cpu-moe', str(layers)]
        if experts != 8:
            args.extend(['--override-kv', f'qwen4exp.expert_used_count=int:{experts}'])
        kw['env'] = dict(os.environ, GGML_OP_OFFLOAD_MIN_BATCH=str(batch))
        return original(args, *a, **kw)

    rt.LOG = folder / 'engine.log'
    rt.CHOICE = folder / 'choice.txt'
    engine = rt.SharedEngine()
    key = 'qwen4-heretic'
    bench['cool']()
    mem = sample()
    if not mem or mem['total_mib']-mem['used_mib'] < 3500:
        raise RuntimeError('Unload Strata and free at least 3500 MiB VRAM')
    try:
        t = time.monotonic()
        with patch.object(rt.subprocess, 'Popen', start):
            engine.load(key, optimize=False)
        load = round(time.monotonic()-t, 3)
        cases = [('mayak', 'full')]
        if name in ('old', 'gpu', 'mixed', 'host', 'hybrid'):
            cases += [('box','full'), ('mayak','short'), ('date','short')]
        else:
            kind = 'unformatted' if name in ('bright', 'duo') else 'compact'
            cases += [(tag, kind) for tag in ('mayak','box','date','code','move')]
        for tag, kind in cases:
            bench['cool']()
            mem = sample()
            if not mem or mem['total_mib']-mem['used_mib'] < 350:
                raise RuntimeError('Low GPU headroom')
            row = bench['ask'](rt.BASE, key, tag, prompt(jobs[tag][0], kind))
            row.update(test=name, load_s=load, kind=kind, cache_mib=cache, share=share,
                       offload_min_batch=batch, threads_batch=10, vram_mib=mem['used_mib'],
                       cpu_layers=layers, experts=experts)
            yield row
        if name in ('resident','k4','k6'):
            from check_quality import check
            score = check(rt, bench['cool'], key)
            Path('quality-'+name+'.local.json').write_text(json.dumps(score, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    finally:
        engine.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profiles', nargs='+', choices=PROFILES)
    parser.add_argument('--output', type=Path, default=Path('engine.local.json'))
    args = parser.parse_args()
    rt.PORT = 18193
    rt.BASE = f'http://127.0.0.1:{rt.PORT}'
    jobs = bench['examples']()
    rows = []
    with tempfile.TemporaryDirectory() as folder:
        for name in args.profiles:
            for row in measure(name, Path(folder), jobs):
                rows.append(row)
                args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2)+'\n', encoding='utf8')


if __name__ == '__main__':
    main()
