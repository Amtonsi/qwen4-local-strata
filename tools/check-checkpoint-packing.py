"""Deterministic property checks. The count proxy is for testing, not model timings."""
from pathlib import Path
import random
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'qwen4-upgrade/strata/4gbVramStrata-v0.2.0-windows-x64'))
from serve.turn_window import stage_resume,expand_history,fit


def run():
    rng=random.Random(317)
    hits=0
    for j in range(200):
        fixed=[dict(role='system',content='Всегда сохраняй факты')]
        task=dict(role='user',content='Сравни исходное с исправлением')
        history=[]
        for n in range(rng.randrange(5,35)):
            letters=rng.choice(('Точка','Данные','Сводка'))
            text='\n'.join(f'{letters} {n}. Ряд {k:03d}. Ячейка С-54. Остаток 17.' for k in range(rng.randrange(1,12)))
            history.extend([dict(role='user',content=text),dict(role='assistant',content='Учёл.',name='А')])
        history[-1]=dict(role='assistant',content='Исправил 17 на 27.')
        source=fixed+history+[task]
        before=repr(source)
        info=dict(used=8192-rng.randint(1,128),total=8192,method='full')
        body=dict(messages=source,chat_template_kwargs={})
        char_total=sum(len(m['content']) for m in source)
        def count(rows,opts):
            return round(sum(len(m['content']) for m in rows)*info['used']/char_total)
        def forbidden(*args):raise AssertionError
        plan=stage_resume(body,info,count,forbidden,checkpoints=True)
        assert repr(source)==before
        if plan:
            assert expand_history(plan[1:-1])==history and plan[:1]==fixed and plan[-1]==task
            assert info['staged']['input']<=info['used']-1024
            ms,used,mode,exact=fit(source,8192,count,{},reason='Шаг 1',packed=plan)
            assert exact and ms[:-1]==plan and ms[-1]['reasoning_content']=='Шаг 1'
            hits+=1
    assert hits==200
    print('tested=200 reversible plans=',hits)


if __name__=='__main__':
    run()
