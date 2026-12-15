import json, random, sys, time
from client import query
mode, fork = sys.argv[1], int(sys.argv[2])
with open('queries.json') as f: queries=json.load(f)
assert query('SELECT version()')[0]==[['484']]
query('CREATE SCHEMA IF NOT EXISTS lake.bench')
query("CREATE TABLE dispersed (customer_id integer, cents integer) WITH (format='PARQUET', external_location='local:///bench/dispersed/')")
assert query('ANALYZE dispersed')[0]==[[11796480]]
rng=random.Random(17017+fork)
for r in range(-16,20):
    for name in rng.sample(['sum','group'],2):
        sql, expected=queries[name]
        start=time.monotonic_ns()
        rows,s=query(sql)
        ms=(time.monotonic_ns()-start)/1e6
        if rows!=expected or s['processedRows']!=11796480 or s.get('spilledBytes',0):
            raise RuntimeError([rows,s])
        print(json.dumps(dict(mode=mode,fork=fork,round=r,case=name,client_ms=round(ms,3),
                   server_ms=s['elapsedTimeMillis'],cpu_ms=s['cpuTimeMillis'],
                   rows=s['processedRows'],input_bytes=s['physicalInputBytes'],
                   exchange=s['internalNetworkInputBytes']),separators=(',',':')),flush=True)
    if r in [-16,-1,19]: print(mode,fork,r,"ok",file=sys.stderr)
