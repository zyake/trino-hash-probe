"""Compare an INTEGER overload with stock SUM and an explicit BIGINT cast."""
from client import query
import json,random,time,sys,hashlib
from pathlib import Path
mode=sys.argv[1]
fork=int(sys.argv[2])
assert query('select version()')[0]==[['484']]
query('CREATE SCHEMA IF NOT EXISTS lake.bench')
query("CREATE TABLE dispersed (customer_id integer, cents integer) WITH (format='PARQUET', external_location='local:///bench/dispersed/')")
assert query('ANALYZE dispersed')[0]==[[11796480]]
cases=json.loads(Path('queries.json').read_text())
def cast(s):
    for col in ['customer_id','cents']:
        s=s.replace('sum('+col+')','sum(CAST('+col+' AS bigint))')
    return s
def emit(**kw):print(json.dumps(kw,separators=(',',':')),flush=True)
for s in ["SELECT sum(x), typeof(sum(x)), sum(x) FILTER (WHERE x<0), sum(x) FILTER (WHERE x IS NULL) FROM (VALUES (INTEGER '2147483647'),(2147483647),(-15),(NULL)) t(x)",
          "SELECT sum(x) FROM (VALUES (CAST(NULL AS INTEGER)), (NULL)) t(x)",
          "SELECT sum(x) FROM (VALUES (CAST(1 AS INTEGER))) t(x) WHERE false",
          "SELECT sum(x) FROM (VALUES (CAST(-2147483648 AS INTEGER)),(-1)) t(x)"]:
    rows=query(s)[0]
    assert rows==query(s.replace('sum(x)','sum(cast(x as bigint))'))[0],rows
    emit(check=s,rows=rows)
assert query("SELECT sum(x) FROM (VALUES (2147483647),(2147483647)) t(x)")[0]==[[4294967294]]
variants=['native','cast'] if mode=='direct' else ['stock']
rng=random.Random(7813+fork)
for i in range(-14,20):
    for q in rng.sample(['group','sum'],2):
        sql,expected=cases[q]
        for variant in rng.sample(variants,len(variants)):
            statement=cast(sql) if variant=='cast' else sql
            t=time.monotonic_ns()
            rows,s=query(statement)
            ms=round((time.monotonic_ns()-t)/1e6,3)
            assert rows==expected and not s.get('spilledBytes',0) and s['processedRows']==11796480,[rows,s]
            emit(fork=fork,variant=variant,case=q,i=i,ms=ms,server=s['elapsedTimeMillis'],cpu=s['cpuTimeMillis'],read=s['physicalInputBytes'],exchange=s['internalNetworkInputBytes'])
    if i in [-14,-1,19]:print(mode,fork,i,'passed',file=sys.stderr)
for variant in variants:
    for q in ['sum','group']:
        sql=cases[q][0]
        statement=cast(sql) if variant=='cast' else sql
        emit(variant=variant,case=q,sql=statement,plan=query('EXPLAIN ANALYZE '+statement)[0][0][0])
    sql="SELECT customer_id, sum(cents), count(*) FROM dispersed GROUP BY customer_id ORDER BY customer_id"
    rows=query(cast(sql) if variant=='cast' else sql)[0]
    assert len(rows)==100000 and sum(r[2] for r in rows)==11796480 and sum(r[1] for r in rows)==59013380682
    emit(variant=variant,groups=len(rows),digest=hashlib.sha256(json.dumps(rows,separators=(',',':')).encode()).hexdigest())
