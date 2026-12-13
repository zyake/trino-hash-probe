"""Local HTTP client running in the same isolated network as the server."""
import hashlib, json, random, sys, time
from client import query

def check(b, msg):
    if not b:
        raise ValueError(msg)

def main():
    mode=sys.argv[1]
    iteration=int(sys.argv[2])
    with open('queries.json') as f:
        queries=json.load(f)
    print('Test',iteration,mode,'Trino',query('SELECT version()')[0], file=sys.stderr)
    query('CREATE SCHEMA IF NOT EXISTS lake.bench')
    for tab in ['dispersed','bygroup']:
        query(f"CREATE TABLE {tab} (customer_id integer, cents integer) WITH (format='PARQUET', external_location='local:///bench/{tab}/')")
        check(query('ANALYZE '+tab)[0]==[[11796480]],'Bad input')
    rng=random.Random(17017+min(iteration,5-iteration))
    for r in range(-14,20):
        for name in rng.sample(list(queries),len(queries)):
            sql,expected=queries[name]
            start=time.monotonic_ns()
            rows,s=query(sql)
            ms=(time.monotonic_ns()-start)/1e6
            check(rows==expected,[sql,rows])
            check(not s.get('spilledBytes',0),'spill')
            check(s['processedRows']==11796480, s)
            record={'mode':mode,'fork':iteration,'round':r,'case':name,'client_ms':round(ms,3),
                    'server_ms':s['elapsedTimeMillis'],'cpu_ms':s['cpuTimeMillis'],
                    'bytes':s['physicalInputBytes'],'exchange':s['internalNetworkInputBytes']}
            print(json.dumps(record,separators=(',',':')),flush=True)
        if r in [-1,9,19]:
            print(mode,iteration,'round',r,'ok',file=sys.stderr)
    for tab in ['dispersed','bygroup']:
        rows,s=query(f'SELECT customer_id, sum(cents), count(*) FROM {tab} GROUP BY customer_id ORDER BY customer_id')
        check(len(rows)==100000 and sum(t[2] for t in rows)==11796480 and sum(t[1] for t in rows)==59013380682, 'full comparison failed')
        digest=hashlib.sha256(json.dumps(rows,separators=(',',':')).encode()).hexdigest()
        print(json.dumps(dict(mode=mode,fork=iteration,table=tab,n=len(rows),sha256=digest)),flush=True)
if __name__=='__main__':
    main()
