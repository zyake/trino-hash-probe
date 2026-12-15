"""Rebuild JIT summaries from the runs directory in the working directory."""
import csv, json, re
from pathlib import Path
from statistics import median as med
def dump(file, records):
    with open(file,'w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(records[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(records)
cases=['sum','group']
modes=['default','inline','c1']
forks=[1,2,3]
methods=['putIfAbsent','getIndex','matchInVector','valueIdentical']
allrows=[]
tiers=[]
stats=[]
for mode in modes:
    for fork in forks:
        p=Path('runs')/f'{mode}-{fork}'
        rows=[json.loads(l) for l in p.with_suffix('.jsonl').read_text().splitlines()]
        assert len(rows)==72 and all(x['mode']==mode and x['fork']==fork and x['rows']==11796480 for x in rows)
        allrows.extend(rows)
        code=p.with_suffix('.code').read_text().splitlines()
        flags=p.with_suffix('.flags').read_text()
        inlines=p.with_suffix('.inlining').read_text().splitlines()
        tier=dict(mode=mode,fork=fork,cap=int(re.search(r'TieredStopAtLevel\s+=\s+(\d+)',flags)[1]))
        assert tier['cap']==(1 if mode=='c1' else 4)
        for name,pat in [('projection','PageProjectionWork/'),('aggr','AggregationLoop/'),('groups','GetNonDictionaryGroupIdsWork.process')]:
            tier[name]=max([int(l.split()[1]) for l in code if pat in l] or [0])
        for method in methods:
            calls=[l.split(f'FlatHash::{method} ')[1] for l in inlines if re.search(r'@ +\d+ +io\.trino\.operator\.FlatHash::'+method+' ',l)]
            tier[method]='absent'
            if calls:
                tail=calls[-1]
                tier[method]=('declined' if 'failed to inline' in tail else 'forced' if 'force inline' in tail else 'hot' if 'inline (hot)' in tail else 'other')
        tiers.append(tier)
        for case in cases:
            sample=[r for r in rows if r['case']==case]
            assert [r['round'] for r in sample]==list(range(-16,20))
            def value(field,lo=0,hi=20):
                return med(r[field] for r in sample if lo<=r['round']<hi)
            stats.append(dict(mode=mode,fork=fork,case=case,first_ms=value('server_ms',-16,-15),
                         warm_tail_ms=value('server_ms',-5,0),server_ms=value('server_ms'),
                         early_ms=value('server_ms',0,10),late_ms=value('server_ms',10,20),
                         cpu_ms=value('cpu_ms'),client_ms=round(value('client_ms'),3)))
for r in stats: print(*r.values())
assert len(allrows)==648 and len(stats)==18
for f in forks:
    assert len({tuple(r['case'] for r in allrows if r['mode']==m and r['fork']==f) for m in modes})==1
assert len({r['input_bytes'] for r in allrows}) == 1
dump('by-jvm.csv',stats)
dump('compilation.csv',tiers)
table=[]
for case in cases:
    for mode in modes:
        row=dict(case=case,mode=mode)
        for field in list(stats[0])[3:]:
            row[field]=med(r[field] for r in stats if r['case']==case and r['mode']==mode)
        if mode=='default': ref=row
        for field in ['server_ms','cpu_ms','late_ms','client_ms']:
            row[field.replace('_ms','_pct')]=round(100*(row[field]/ref[field]-1),2)
        table.append(row)
        print(*row.values())
dump('summary.csv',table)
