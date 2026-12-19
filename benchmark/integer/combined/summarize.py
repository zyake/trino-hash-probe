"""Validate correctness and report medians across three fresh processes, separately by query."""
import csv, hashlib, json, statistics as st
from pathlib import Path
from collections import Counter
M=st.median
D=Path('runs')
modes=['duckdb','stock','packed','dense']
cases=['group','sum','cast']
order=[['duckdb','stock','packed','dense'],['packed','dense','duckdb','stock'],['dense','stock','packed','duckdb']]
def check(ok,*msg):
    if not ok: raise ValueError(msg)
def digest(rows):
    return hashlib.sha256(json.dumps(rows,separators=(',',':')).encode()).hexdigest()
def save(file,rows):
    with (D/file).open('w') as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
def analyze(partial=False):
    ref=json.loads(Path('queries.json').read_text())
    canonical=json.loads((D/'queries.json').read_text())
    oracle=(D/'oracle.txt').read_text().split()[0]
    check(oracle=='8b2c2ecd3a6f91fb2669006d2113826d4374f76e7bd5ae4e0de90fd0907dbc6c','unexpected synthetic data')
    for case in cases:
        q,ans=ref['group' if case=='cast' else case]
        if case=='cast': q=q.replace('sum(cents)','sum(CAST(cents AS bigint))')
        check(canonical[case]==[q,ans,11796480],case)
    byprocess=[];schedule={};series={};exchanges=Counter()
    for f in [1,2,3]:
        for slot,mode in enumerate(order[f-1],1):
            p=D/f'{f}-{mode}'
            if partial and not p.with_suffix('.jsonl').exists():continue
            info=json.loads(p.with_suffix('.json').read_text())
            proof=json.loads(p.with_suffix('.check').read_text())
            check(proof['groups']==100000 and proof['digest']==oracle,p)
            rows=list(map(json.loads,p.with_suffix('.jsonl').read_text().splitlines()))
            check(len(rows)==108,p)
            sh=[(r['case'],r['round']) for r in rows]
            check(sh==schedule.setdefault(f,sh),p,'schedule differs')
            for case in cases:
                plan=proof['plans'][case]
                if mode=='duckdb':
                    check(info['version'].startswith('v2.0.1,4,') and '11,796,480 rows' in plan,p,case)
                    check(('Hash Group By' in plan)==(case!='sum'),p,case)
                else:
                    check(info['version']=='484' and info['task_concurrency']=='4' and '11796480 rows' in plan,p,case)
                    cast=mode=='stock' or case=='cast'
                    check(('ScanProject[' in plan)==cast and ('CAST(cents AS bigint)' in plan)==cast,p,case)
                    check(('TableScan[' in plan)!=cast,p,case)
                    check(('1599025 rows' in plan)==(case!='sum'),p,case)
                trials=[r for r in rows if r['case']==case]
                check([r['round'] for r in trials]==list(range(-16,20)),p,case)
                for r in trials:
                    check((r['fork'],r['slot'],r['mode'])==(f,slot,mode),p)
                    check(r['sha256']==digest(canonical[case][1]) and r['ms']>0 and r['cpu_ms']>0,p)
                    if mode!='duckdb':
                        check(r['input_rows']==11796480 and r['physical_bytes']==95162688 and r['spilled']==0,p,case)
                        if r['round']>=0:exchanges[case,r['exchange_bytes']]+=1
                measured=trials[16:]
                wall=[r['ms'] for r in measured]
                cpu=[r['cpu_ms'] for r in measured]
                q1,median,q3=st.quantiles(wall,n=4,method='inclusive')
                rec=dict(process=f,slot=slot,engine=mode,case=case,median_ms=median,q1_ms=q1,q3_ms=q3,
                    last10_ms=M(wall[-10:]),cgroup_cpu_ms=M(cpu),sampler_gap_ms=M(info['sample_gaps_us'])/1000)
                byprocess.append(rec)
                series[f,mode,case]=rec
                if partial:print(p.name,case,round(median,2),round(M(cpu),2))
    print('Exchange bytes',exchanges)
    if partial:return
    check(len(byprocess)==36,'Process count')
    save('per-process.csv',byprocess)
    print('All 12 processes, 36 plans, 12 full ordered outputs, 576 warmups and 720 timed results validated.')
    summaries=[]
    for case in cases:
        def values(mode,field='median_ms'):
            return [series[i,mode,case][field] for i in [1,2,3]]
        stock=values('stock');duck=values('duckdb')
        for mode in modes:
            wall=values(mode);ms=M(wall);cpu=M(values(mode,'cgroup_cpu_ms'))
            change=100*(1-ms/M(stock))
            gapclosed=100*(M(stock)-ms)/(M(stock)-M(duck))
            record=dict(case=case,engine=mode,median_ms=ms,low_process_ms=min(wall),high_process_ms=max(wall),
                cgroup_cpu_ms=cpu,last10_ms=M(values(mode,'last10_ms')),latency_reduction_vs_stock_pct=change,
                speedup_vs_stock=M(stock)/ms,time_vs_duckdb=ms/M(duck),gap_closed_pct=gapclosed,
                processes_faster_than_stock=sum(a<b for a,b in zip(wall,stock)),processes_slower_than_duck=sum(a>b for a,b in zip(wall,duck)))
            summaries.append(record)
            print(case,mode,*(round(x,3) for x in list(record.values())[2:]),'ms by run',[round(x,2) for x in wall])
    save('summary.csv',summaries)
if __name__=='__main__':analyze()
