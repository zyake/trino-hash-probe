from pathlib import Path
import csv,json,statistics as st
from collections import defaultdict
M=st.median
names=['base','pre','wide','raw','packed','dense']
def write(f,rows):
 with open('runs/'+f+'.csv','w') as h:
  w=csv.DictWriter(h,list(rows[0]))
  w.writeheader()
  w.writerows(rows)
def capture(s):
 data=list(map(json.loads,open(f'runs/{s}.jsonl')))
 tokens=[int(l.split('_')[1]) for l in open('runs/'+s+'.tokens')]
 assert tokens==[z['token'] for z in data] and len(tokens)==len(set(tokens))
 return data
def sql(n=3):
 out=[]
 z=capture('trace-1')
 assert len(z)==8 and {v['token'] for v in z}==set(range(100,104))|set(range(200,204))
 times={}
 oracle=Path('runs/oracle.txt').read_text().split()[0]
 for fork in range(1,n+1):
  rows=capture(f'timed-{fork}')
  assert len(rows)==180
  for v in names:
   group=[t for t in rows if t['variant']==v]
   assert all(t['token']%10==names.index(v) for t in group)
   trial=group[:-2]
   assert [t['round'] for t in trial]==list(range(-12,16)) and all(t['read']==95162688 for t in trial)
   assert group[-1]['digest']==oracle
   plan=group[-2]['plan']
   assert all(a in plan for a in ['Aggregate[type = PARTIAL','Aggregate[type = FINAL','CAST(cents AS bigint)','1599025 rows','11796480 rows','ScanProject','100000 rows'])
   times[fork,v]=trial[12:]
 print('timed exchange',sorted(set(t['exchange'] for arr in times.values() for t in arr)))
 for metric in ['elapsed','cpu','server']:
  for ref in ('base','raw','pre'):
   for v in names:
    if (ref=='raw' and v!='packed') or (ref=='pre' and v not in ['wide','dense']):continue
    pcts=[]; med0=[]; med1=[]
    for fork in range(1,n+1):
     a=[r[metric] for r in times[fork,ref]]
     b=[r[metric] for r in times[fork,v]]
     med0.append(M(a));med1.append(M(b))
     changes=[100*(1-y/x) for x,y in zip(a,b)]
     pcts.extend(changes)
     out.append(stats(fork,metric,ref,v,M(a),M(b),changes))
    row=stats('all',metric,ref,v,M(med0),M(med1),pcts)
    out.append(row)
    if metric!='server':print(metric,ref,v,[round(x,1) for x in med1],row['ms'],row['reduction_pct'],row['paired_med'],row['wins'])
 write('timings',out)
def stats(fork,metric,ref,v,a,b,changes):
 q=st.quantiles(changes,n=4,method='inclusive')
 return dict(fork=fork,metric=metric,reference=ref,variant=v,ref_ms=round(a,4),ms=round(b,4),reduction_pct=round(100*(1-b/a),3),paired_q1=round(q[0],3),paired_med=round(q[1],3),paired_q3=round(q[2],3),wins=sum(x>0 for x in changes),ties=changes.count(0),rounds=len(changes))
def locality():
 rec=defaultdict(dict)
 for r in csv.DictReader(open('runs/locality.csv')):
  n=int(r['groups']);seed=int(r['seed']);i=int(r['round']);t=int(r['table_id'])
  assert int(r['capacity'])=={100000:131072,800000:1048576}[n]
  rec[n,r['order'],t,seed][i]=int(r['ns'])/int(r['rows'])
 assert len(rec)==48 and all(len(v)==14 for v in rec.values())
 out=[]
 for n in (100000,800000):
  for order in ('keys','shuffled','slots','runs8'):
   for table in (0,1):
    times=[M(rec[n,order,table,s].values()) for s in range(3)]
    print(n,order,table,*[round(t,3) for t in times],round(M(times),3))
    out.append(dict(groups=n,order=order,table=table,ns_per_lookup=round(M(times),4),**{f'fork{s}':round(t,4) for s,t in enumerate(times)}))
 write('locality-summary',out)
if __name__=='__main__':
 sql()
 locality()
