"""Extra synthetic long chats, compared end-to-end with regular chat on the same backend."""
import argparse
import json
from pathlib import Path
import runpy

bench = runpy.run_path(str(Path(__file__).with_name('bench-long.py')))
cases = runpy.run_path(str(Path(__file__).with_name('bench-revisions.py')))['CASES']+[
    ('plain-id','Какой код проекта Гранит? Только число.', ['Код проекта Гранит — 4932.'],'4932'),
    ('new-box','Какая ячейка у заказа Алмаз? Только обозначение.',
     ['Для заказа Алмаз зарезервировали ячейку Р-27.'],'Р-27'),
    ('new-time','Во сколько в итоге встреча по Сосне? Только время.',
     ['Встреча по проекту Сосна в среду в 15:15.', 'Перенесли на пятницу в 17:30.'],'17:30'),
]


def history(question, lines):
    rows=[]
    for i in range(40):
        msg=(lines[i-4] if 4<=i<4+len(lines) else
             f'Запись {i+1}. Сверяем перечень материалов, количество листов и печатные экземпляры. Проверили документы.')
        rows.extend([dict(role='user',content=msg),dict(role='assistant',content='Принято.')])
    return rows+[dict(role='user',content=question)]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=Path('fields.local.json'))
    args=parser.parse_args()
    url='http://127.0.0.1:18080'
    rows=[]
    for index,(name,query,lines,expected) in enumerate(cases):
        for control in ((True,False) if index%2==0 else (False,True)):
            bench['cool']()
            with bench['HTTP'].open(url+'/health',timeout=5) as r:
                h=json.load(r)
            if h['busy'] or not h['loaded'] or h['model_id']!='qwen4-heretic':
                raise RuntimeError('Requires an idle Heretic server')
            row=bench['ask'](url,h['model_id'],name,history(query,lines),expected=expected,chat_control=control)
            if row['index_hit'] is not False or row['origin']!='retrieval' or (control and row['field']):
                raise RuntimeError('Unexpected context path')
            rows.append(dict(row,expected=expected,control=control))
            args.output.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    if not all(r['correct'] and bench['complete'](r) for r in rows if not r['control']):
        raise SystemExit('Extra answer failed verification')


if __name__=='__main__':
    main()
