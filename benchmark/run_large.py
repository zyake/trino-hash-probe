"""Test the gated variant on a new high-cardinality SQL workload."""
import csv, json, random, sys, time
from client import query
from run_trials import check
from run_paired import set_trial

fork=int(sys.argv[1])
wide=len(sys.argv)>2 and sys.argv[2]=="wide"
source='wide' if wide else 'many'
with open('runs/wide-reference.csv' if wide else 'runs/large-reference.csv') as f:
    totals,*expected=[list(map(int,r)) for r in csv.reader(f)]
check(totals==[12800000,6400000 if wide else 3200000,64028744685] and len(expected)==10,totals)
set_trial(0)
print('Large table',fork,'Trino',query('SELECT version()')[0],file=sys.stderr)
query('CREATE SCHEMA IF NOT EXISTS lake.bench')
query(f"CREATE TABLE many (customer_id integer, cents integer) WITH (format='PARQUET', external_location='local:///bench/{source}/')")
check(query('ANALYZE many')[0]==[[12800000]],'Bad input')
sql="SELECT customer_id,sum(cents) AS revenue FROM many GROUP BY customer_id ORDER BY revenue DESC,customer_id LIMIT 10"
use_default=len(sys.argv)>2 and sys.argv[2] in ("default","wide")
option=None if use_default else "task_concurrency=1"
if use_default:
    print(query("SHOW SESSION LIKE 'task_concurrency'")[0],file=sys.stderr)
orders=[0,1]*6
random.Random(27401+fork).shuffle(orders)
n=0
for r in range(-6,12):
    first=orders[r] if r>=0 else r & 1
    for enabled in (first,1-first):
        n+=1
        token=2*n+enabled
        set_trial(token)
        start=time.monotonic_ns()
        rows,s=query(sql,option)
        ms=(time.monotonic_ns()-start)/1e6
        check(rows==expected, [sql,rows,expected])
        check(not s.get('spilledBytes',0),'spill')
        check(s['processedRows']==12800000,s)
        rec=dict(fork=fork,case='wide' if wide else 'large',pair=r,patched_first=first,enabled=enabled,token=token,
                 client_ms=round(ms,3),server_ms=s['elapsedTimeMillis'],cpu_ms=s['cpuTimeMillis'],
                 bytes=s['physicalInputBytes'],exchange=s['internalNetworkInputBytes'])
        print(json.dumps(rec,separators=(',',':')),flush=True)
    if r in [-6,-1,5,11]: print('large',fork,'pair',r,'ok',file=sys.stderr)
# Diagnostic plan is separate from the measured sequence.
set_trial(999)
rows,_=query('EXPLAIN ANALYZE '+sql,option)
print(rows[0][0],file=sys.stderr)
