"""Paired quality check on extra synthetic examples, outside the TTFT series."""
import argparse
import json
from pathlib import Path
import runpy
import urllib.request

bench = runpy.run_path(str(Path(__file__).with_name('bench-long.py')))
from serve.context_search import compact_question, numeric_format
from serve.russian import DEFAULT_CHAT

# Both prompts get identical facts. The old formatter is frozen at v1.1.0.
CASES = [
    ('original', 'Какой код проекта Лотос был в начале? Только число.',
     ['Код проекта Лотос — 312.', 'Исправление: 874 вместо 312.'], '312'),
    ('current', 'Какой номер заказа Рубин теперь? Только число.',
     ['Номер заказа Рубин — 248.', 'Уточнение: 356 вместо 248.',
      'Исправление: 918 вместо 356.'], '918'),
    ('leading-zero', 'Какая ячейка у заказа Янтарь? Только обозначение.',
     ['Для заказа Янтарь зарезервировали ячейку Д-07.'], 'Д-07'),
    ('rescheduled', 'Во сколько в итоге созвон по Весне? Только время.',
     ['Созвон по проекту Весна в среду в 11:30.', 'Перенесли на пятницу в 09:45.'], '09:45'),
]


def pair(question, lines):
    old = [dict(role='system', content='Цитаты. Новое важнее. Не гадай. Без Markdown.'),
           dict(role='user', content='\n'.join(lines)+'\n\n'+question)]
    new = compact_question([dict(role='system', content=DEFAULT_CHAT)],
                           [dict(role='user', content=question)], ['П: '+x for x in lines])
    if not new:
        raise RuntimeError('Example did not exercise the new formatter')
    return [('v1.1', old), ('current', new)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('revisions.local.json'))
    args = parser.parse_args()
    rows = []
    for index, (name, question, lines, expected) in enumerate(CASES):
        variants = pair(question, lines)
        for version, messages in (variants[::-1] if index % 2 else variants):
            bench['cool']()
            with bench['HTTP'].open('http://127.0.0.1:18080/health', timeout=5) as r:
                status = json.load(r)
            if status['busy'] or not status['loaded'] or status['model_id'] != 'qwen4-heretic':
                raise RuntimeError('Requires an idle Heretic server')
            body = dict(messages=messages, model=status['model_id'], temperature=0,
                        seed=317, cache_prompt=False, max_tokens=24, stream=False)
            if version == 'current' and messages != variants[0][1]:
                if status.get('lookup_template') and messages[0]['content']=='Без Markdown.':
                    body['chat_template_kwargs'] = {'strata_lookup':True}
                grammar = numeric_format(question, ['П: '+x for x in lines], body)
                if grammar:
                    body['grammar'] = grammar
            req = urllib.request.Request('http://127.0.0.1:18082/v1/chat/completions',
                    json.dumps(body).encode(), {'Content-Type':'application/json'})
            with bench['HTTP'].open(req, timeout=90) as r:
                result = json.load(r)
            choice = result['choices'][0]
            value = choice['message']['content'].strip()
            if result['timings']['cache_n'] != 0:
                raise RuntimeError('Unexpected cache hit')
            ok = choice['finish_reason']=='stop' and value.rstrip('.!') == expected
            rows.append(dict(case=name, version=version, expected=expected,
                             output=value, correct=ok, cached=0,
                             original_quotes=messages==variants[0][1]))
            print(name, version, ok, repr(value), flush=True)
            args.output.write_text(json.dumps(rows, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    for i in range(0, len(rows), 2):
        scored = {row['version']: row['correct'] for row in rows[i:i+2]}
        if not scored['current']:
            raise SystemExit('Incorrect answer in current version')


if __name__ == '__main__':
    main()
