import sys,json,hashlib,random,time
from pathlib import Path
from client import query
mode=sys.argv[1]
fork=int(sys.argv[2])
def choose(num):
 f=Path('/choice/new-mode')
 f.write_text(str(num))
 f.replace('/choice/mode')
def emit(**k):print(json.dumps(k,separators=(',',':')),flush=True)
assert query('select version()')[0]==[['484']]
query('CREATE SCHEMA IF NOT EXISTS lake.bench')
sql,expected=json.loads(Path('queries.json').read_text())['group']
tables=['dispersed','bygroup','byfile','bykey'] if mode=='trace' else ['dispersed']
for name in tables:
 query(f"CREATE TABLE {name} (customer_id integer, cents integer) WITH (format='PARQUET', external_location='local:///bench/{name}/')")
 assert query('ANALYZE '+name)[0]==[[11796480]]
def trial(num,table,r,variant):
 choose(num)
 st=time.monotonic_ns()
 rows,s=query(sql.replace('dispersed',table))
 ms=(time.monotonic_ns()-st)/1e6
 assert rows==expected and not s.get('spilledBytes',0) and s['processedRows']==11796480,(rows,s)
 emit(token=num,table=table,round=r,variant=variant,elapsed=round(ms,3),server=s['elapsedTimeMillis'],cpu=s['cpuTimeMillis'],read=s['physicalInputBytes'],exchange=s['internalNetworkInputBytes'])
if mode=='trace':
 for i,name in enumerate(tables):
  trial(100+i,name,0,'instrumented')
  choose(200+i)
  emit(token=200+i,table=name,plan=query('EXPLAIN ANALYZE '+sql.replace('dispersed',name))[0][0][0])
if mode=='timed':
 variants=['base','pre','wide','raw','packed','dense']
 rng=random.Random(1853+fork)
 seq=0
 def mint(v):
  global seq
  seq+=1
  return 10*seq+variants.index(v)
 for r in range(-12,16):
  for v in rng.sample(variants,len(variants)):
   trial(mint(v),'dispersed',r,v)
  if r in [-12,-1,7,15]:print('ok',fork,r,file=sys.stderr)
 for v in variants:
  num=mint(v)
  choose(num)
  emit(variant=v,token=num,plan=query('EXPLAIN ANALYZE '+sql)[0][0][0])
  num=mint(v)
  choose(num)
  rows=query('SELECT customer_id,sum(cents),count(*) FROM dispersed GROUP BY customer_id ORDER BY customer_id')[0]
  digest=hashlib.sha256(''.join(f'{a},{b},{c}\n' for a,b,c in rows).encode()).hexdigest()
  assert len(rows)==100000 and digest==Path('runs/oracle.txt').read_text().split()[0],digest
  emit(variant=v,token=num,digest=digest)
