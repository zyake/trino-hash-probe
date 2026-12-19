from collections import defaultdict,Counter
from pathlib import Path
import json,csv
names='token initial capacity groups fixed cached calls hv iv checks firstHits firstInserts homeHits homeInserts resizes moves resizeProbes maxDepth highLoad highExtra'.split()
rows=defaultdict(list)
for r in csv.reader(open('runs/trace-1.csv')):
 assert r[5]=='false' and r[4]=='5' and len(r)==149
 r[5]=0
 z=dict(zip(names,map(int,r)))
 hist=list(map(int,r[20:]))
 assert z['maxDepth']<128 and sum(hist)==z['calls'] and sum(i*n for i,n in enumerate(hist))==z['hv']+z['iv']
 assert hist[1]==z['firstHits']+z['firstInserts']
 z['hits']=z['calls']-z['groups']
 z['rejected']=z['checks']-z['hits']
 z['multi']=z['calls']-hist[1]
 z['extra']=z['hv']+z['iv']-z['calls']
 z['notHome']=z['calls']-z['homeHits']-z['homeInserts']
 z['fivePlus']=sum(hist[5:])
 z['tenPlus']=sum(hist[10:])
 z['tables']=1
 assert z['hits']>=0 and z['rejected']>=0
 stage='partial' if z['calls']==737280 else 'final'
 rows[z['token'],stage].append(z)
 rows[z['token'],'all'].append(z)
out=[]
for label in map(json.loads,open('runs/trace-1.jsonl')):
 tok=label['token']
 for stage in ['partial','final','all']:
  a=rows[tok,stage]
  assert len(a)=={'partial':16,'final':4,'all':20}[stage]
  z={k:sum(t[k] for t in a) for k in a[0] if k not in ['token','fixed','initial','cached']}
  z['maxDepth']=max(t['maxDepth'] for t in a)
  if stage=='partial':
   assert z['calls']==11796480
   n=z['groups']
  if stage=='final':assert z['calls']==n and z['groups']==100000
  if stage=='all':assert z['hits']==11696480
  c=z['calls']
  z.update(first_pct=round(100*(1-z['multi']/c),4),home_pct=round(100*(1-z['notHome']/c),4),false_per_call=round(z['rejected']/c,6),vectors_per_call=round(1+z['extra']/c,6))
  out.append(dict(token=tok,layout=label['table'],stage=stage,**z))
  if tok==100 or stage=='all': print(tok,stage,' '.join(f'{k}={z[k]}' for k in ('calls','groups','hits','checks','rejected','moves','home_pct','first_pct','vectors_per_call','maxDepth','highLoad','highExtra','extra','fivePlus')))
with open('runs/trace-summary.csv','w') as f:
 w=csv.DictWriter(f,list(out[0]))
 w.writeheader();w.writerows(out)
