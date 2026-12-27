from pathlib import Path
import json,statistics
d=Path(__file__).parent
answers={'json':{'open':[28,31]},'math':'43','py':'56','ru':'После обновления обе службы были остановлены.','sort':'a,b,aa,bb,cc','state':'СОСНА-17 КЛЁН-48','logic':'АВБ'}
report=[]
for name in ['g3','g2','h3','h2','q4']:
    run=json.loads((d/('llama-'+name+'.json')).read_text('utf8'))
    rows=[x for x in run if x['case'] in answers]
    valid=[]
    for row in rows:
        value=row['text'].strip()
        if row['case']=='json':
            try:value=json.loads(value)
            except ValueError:pass
        if value==answers[row['case']] and row['finish']=='stop':
            valid.append(row['case'])
    out=dict(model=name,passed=valid,total=len(rows),median_s=round(statistics.median(x['s'] for x in rows),2),sum_s=round(sum(x['s'] for x in rows),2))
    report.append(out)
    print(out)
(d/'scores.json').write_text(json.dumps({'expected':answers,'results':report},indent=2,ensure_ascii=False),encoding='utf8')
