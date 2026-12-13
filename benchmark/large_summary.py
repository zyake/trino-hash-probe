"""Analyze the high-cardinality experiments separately. Negative time change means faster."""
from collections import defaultdict
from pathlib import Path
import csv,json
from statistics import median,quantiles

results=[]
for setting in ['large','default','wide']:
    groups=6400000 if setting=="wide" else 3200000
    numbers=defaultdict(list)
    for f in [1,2]:
        stem=f'runs/{setting}-{f}'
        rows=[json.loads(r) for r in Path(stem+'.jsonl').read_text().splitlines()]
        assert len(rows)==36
        seen=[int(x.split('_')[-1]) for x in Path(stem+'-modes.txt').read_text().splitlines()]
        assert seen==[r['token'] for r in rows]+[999], (seen,stem)
        assert all(x['token']==n*2+x['enabled'] and x['fork']==f for n,x in enumerate(rows,1))
        assert f'{groups} rows' in Path(stem+'-plan.txt').read_text()
        for idx,(first,second) in enumerate(zip(rows[::2],rows[1::2])):
            assert first['pair']==second['pair']==idx-6
            assert first['enabled']==first['patched_first']==1-second['enabled']==second['patched_first']
            a,b=sorted((first,second),key=lambda t:t['enabled'])
            if idx>=6:
                for metric in ['client_ms','cpu_ms','server_ms','bytes','exchange']:
                    numbers[metric].append((f,first['enabled'],a[metric],b[metric]))
    for m,values in numbers.items():
        for fork in ('all',1,2):
            selected=[s for s in values if fork=='all' or s[0]==fork]
            n=len(selected)
            assert n==(24 if fork=='all' else 12) and 2*sum(s[1] for s in selected)==n
            x=[s[2] for s in selected]
            y=[s[3] for s in selected]
            d=[100*(b/a-1) for a,b in zip(x,y)]
            p,q,r=quantiles(d,method='inclusive')
            wins=sum(v<0 for v in d)
            record=dict(groups=groups,task_concurrency=1 if setting=='large' else 'default',metric=m,fork=fork,n=n,
                off_median=round(median(x),4),on_median=round(median(y),4),
                pct_of_medians=round(100*(median(y)/median(x)-1),3),
                paired_pct_p25=round(p,3),paired_pct_median=round(q,3),paired_pct_p75=round(r,3),
                wins=wins,ties=d.count(0))
            results.append(record)
            if fork=='all' or m=='client_ms': print(*record.values(),flush=True)
with open('large.csv','w',newline='') as stream:
    w=csv.DictWriter(stream,fieldnames=results[0].keys())
    w.writeheader()
    w.writerows(results)
