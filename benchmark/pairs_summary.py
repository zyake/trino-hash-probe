"""Verify randomized trials, report pooled and per-fork paired effects. Python stdlib only."""
import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import median,quantiles

results=[]
def summarize(family,scenario,metric,groups,capacity,obs):
    for key in ['all',*sorted(set(x[0] for x in obs))]:
        pairs=[t for t in obs if key=='all' or t[0]==key]
        assert len(pairs)==(48 if key=='all' else 24)
        assert sum(t[1] for t in pairs)*2==len(pairs)
        a=[p[2] for p in pairs]
        b=[p[3] for p in pairs]
        pct=[100*(y/x-1) for x,y in zip(a,b)]
        q=quantiles(pct,method='inclusive')
        wins=sum(x>y for x,y in zip(a,b))
        results.append(dict(test=family,case=scenario,groups=groups,capacity=capacity,metric=metric,
                            fork=key,n=len(pairs),off_median=round(median(a),4),on_median=round(median(b),4),
                            pct_of_medians=round(100*(median(b)/median(a)-1),3),
                            paired_pct_p25=round(q[0],3),paired_pct_median=round(q[1],3),
                            paired_pct_p75=round(q[2],3),wins=wins,ties=pct.count(0)))

def queries():
    records=defaultdict(list)
    for f in [1,2]:
        rows=[json.loads(x) for x in Path(f'runs/pair-{f}.jsonl').read_text().splitlines()]
        assert len(rows)==216
        intended=[r['token'] for r in rows if r['case']!='sum']
        observed=[int(x.split('_')[-1]) for x in Path(f'runs/pair-{f}-modes.txt').read_text().splitlines()]
        assert observed==intended, (f, len(observed),len(intended))
        assert len(observed)==144
        assert all(x['token']==2*j+x['enabled'] and x['fork']==f for j,x in enumerate(rows,1))
        for first,second in zip(rows[::2],rows[1::2]):
            name=first['case']
            assert first['pair']==second['pair'] and name==second['case']
            assert first['enabled']==first['patched_first']==1-second['enabled']==second['patched_first']
            a,b=sorted([first,second],key=lambda x:x['enabled'])
            if a['pair']>=0:
                for metric in ['client_ms','server_ms','cpu_ms','bytes','exchange']:
                    records[name,metric].append((f,first['enabled'],a[metric],b[metric]))
        assert len({(r['case'],r['pair'],r['enabled']) for r in rows})==216
    for (name,m),obs in sorted(records.items()):
        summarize('SQL',name,m,100000 if name!='sum' else 0,'',obs)

def micro(file,forks,cases):
    records=defaultdict(list)
    with open('runs/'+file+'.csv') as handle:
        rows=list(csv.DictReader(handle))
    assert len(rows)==cases*48
    assert {int(r['fork']) for r in rows}==set(forks)
    assert len({(r['scenario'],r['fork'],r['pair']) for r in rows})==len(rows)
    for r in rows:
        n=int(r['rows'])
        assert n==1048576
        records[r['scenario'],int(r['groups']),int(r['capacity'])].append(
            (int(r['fork']),int(r['patched_first']),int(r['original_ns'])/n,int(r['patched_ns'])/n))
    for (name,size,cap),obs in records.items():
        summarize(file,name,'ns_per_row',size,cap,obs)

if __name__=='__main__':
    queries()
    micro('lookups',[0,1],4)
    micro('scale',[2,3],7)
    with open('paired.csv','w',newline='') as h:
        writer=csv.DictWriter(h,fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    for r in results:
        if r['fork']=='all':
            print(r['test'],r['case'],r['metric'],r['off_median'],r['on_median'],r['paired_pct_median'],r['wins'])
