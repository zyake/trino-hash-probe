"""Validate every SQL run and derive per-fork and pooled medians."""
import csv,json,statistics as st
from pathlib import Path
from collections import Counter

def main():
    allrows=[]
    aggs=[]
    cases=['group','ordered','sum']
    for i in range(1,5):
        expected='original' if i in (1,4) else 'patched'
        path=Path('runs')/f'{i}.jsonl'
        if not path.exists():continue
        rows=[json.loads(line) for line in path.read_text().splitlines()]
        data=[row for row in rows if 'round' in row]
        for case in cases:
            group=[row for row in data if row['case']==case and row['round']>=0]
            if group:
                print(i,expected,case,len(group),*(round(st.median(x[k] for x in group),2) for k in ('client_ms','server_ms','cpu_ms')))
        if len(rows)<104:continue
        assert len(rows)==104 and all(row['mode']==expected and row['fork']==i for row in rows)
        assert {(r['case'],r['round']) for r in data}=={(c,j) for c in cases for j in range(-14,20)}
        assert 'prefetchFirstBuckets' in Path(f'runs/{i}-api.txt').read_text() if expected=='patched' else 'prefetchFirstBuckets' not in Path(f'runs/{i}-api.txt').read_text()
        assert {r['table'] for r in rows if 'table' in r}=={'dispersed','bygroup'}
        aggs.extend(row for row in rows if 'sha256' in row)
        allrows.extend(data)
    if len(allrows)!=408:raise SystemExit('Waiting for four complete forks')
    assert len(aggs)==8 and len({a['sha256'] for a in aggs})==1 and all(a['n']==100000 for a in aggs)
    print('All 8 complete group result digests match',aggs[0]['sha256'])
    print('Physical bytes:',Counter(t['bytes'] for t in allrows))
    data=[r for r in allrows if r['round']>=0]
    assert len(data)==240
    with open('trials.csv','w',newline='') as f:
        w=csv.DictWriter(f,allrows[0].keys());w.writeheader();w.writerows(allrows)
    with open('summary.csv','w',newline='') as f:
        w=csv.writer(f)
        w.writerow(['query','metric','original_p25','original_median','original_p75','patched_p25','patched_median','patched_p75','median_change_pct'])
        for case in cases:
            for k in ('client_ms','server_ms','cpu_ms','bytes','exchange'):
                p,q=[st.quantiles([r[k] for r in data if r['case']==case and r['mode']==mode],n=4,method='inclusive') for mode in ['original','patched']]
                values=[case,k,*[round(v,4) for v in p+q],round(100*(q[1]/p[1]-1),2)]
                print(*values);w.writerow(values)
if __name__=='__main__':main()
