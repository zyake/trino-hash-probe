"""Check captured plans, trial counts and correctness. Usage: python3 verify.py [runs]"""
from pathlib import Path
import json,sys,csv
from statistics import median as med

def records(p):return [json.loads(l) for l in p.read_text().splitlines()]
def verify(runs):
    results={}
    hashes=[]
    for v,forks in [('stock',2),('direct',3)]:
        for fork in range(1,forks+1):
            data=records(runs/f'{v}-{fork}.jsonl')
            assert [r['rows'] for r in data if 'check' in r]==[[[4294967279,'bigint',-15,None]],[[None]],[[None]],[[-2147483649]]]
            for variant in (['stock'] if v=='stock' else ['cast','native']):
                sub=[r for r in data if r.get('variant')==variant]
                digest,=[r['digest'] for r in sub if r.get('groups')==100000]
                hashes.append(digest)
                for name in ('sum','group'):
                    plan,=[r['plan'] for r in sub if 'plan' in r and r['case']==name]
                    assert 'Trino version: 484' in plan and '11796480 rows' in plan
                    if variant=='native':
                        assert ('sum(customer_id)' in plan)==(name=='sum')
                        assert 'TableScan[' in plan and 'ScanProject[' not in plan and 'CAST(' not in plan and 'sum(cents)' in plan
                    else:
                        assert 'ScanProject[' in plan and 'CAST(cents AS bigint)' in plan
                        assert ('CAST(customer_id AS bigint)' in plan)==(name=='sum')
                    rr=[r for r in sub if r.get('case')==name and 'i' in r]
                    assert [r['i'] for r in rr]==list(range(-14,20))
                    assert all(r['fork']==fork and r['read']==95162688 for r in rr)
                    results[name,variant,fork]=rr[14:]
    assert len(set(hashes))==1 and len(hashes)==8
    assert sum(len(rr) for rr in results.values())==320
    print('Validated 16 plans and 8 group digests',hashes[0])
    rows=[]
    for name in ('sum','group'):
        for metric in ('ms','server','cpu','read','exchange'):
            for variant in ('stock','cast','native'):
                series=[[r[metric] for r in records] for (q,v,f),records in results.items() if (q,v)==(name,variant)]
                values=[med(a) for a in series]
                print(name,metric,variant,values,'median',med(values))
                rows.append([name,metric,variant,*values,*(['']*(3-len(values))),med(values)])
                if variant=='cast':base=series
                if variant=='native' and metric in ('ms','server','cpu'):
                    pairs=[(x,y) for a,b in zip(base,series) for x,y in zip(a,b)]
                    print('  % reduction',round(100*(1-med(values)/med(map(med,base))),2),'wins',sum(x>y for x,y in pairs),'of',len(pairs),'paired median %',round(med(100*(1-y/x) for x,y in pairs),2))
                    for r in [slice(10),slice(10,None)]:
                        print('  half by fork %',[round(100*(1-med(b[r])/med(a[r])),1) for a,b in zip(base,series)])
    with (runs.parent/'local.csv').open('w') as f:
        w=csv.writer(f)
        w.writerow(['query','field','variant','jvm1','jvm2','jvm3','median_of_medians'])
        w.writerows(rows)
if __name__=='__main__':
    verify(Path(sys.argv[1]) if len(sys.argv)>1 else Path('runs'))
