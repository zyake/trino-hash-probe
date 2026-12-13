"""One query at a time, randomized AB/BA pairs. The controller runs outside the server."""
import json, random, sys, time
from pathlib import Path
from client import query
from run_trials import check

def set_trial(number):
    temp=Path('/choice/new-mode')
    temp.write_text(f'{number:08d}')
    temp.replace('/choice/mode')

def main():
    fork=int(sys.argv[1])
    queries=json.loads(Path("queries.json").read_text())
    print('Paired run',fork,'Trino',query('SELECT version()')[0],file=sys.stderr)
    set_trial(0)
    query('CREATE SCHEMA IF NOT EXISTS lake.bench')
    for tab in ['dispersed','bygroup']:
        query(f"CREATE TABLE {tab} (customer_id integer, cents integer) WITH (format='PARQUET', external_location='local:///bench/{tab}/')")
        check(query('ANALYZE '+tab)[0]==[[11796480]],'Bad input')
    rng=random.Random(8501+fork)
    orders={}
    for name in queries:
        orders[name]=[0,1]*12
        rng.shuffle(orders[name])
    seq=0
    for r in range(-12,24):
        for name in rng.sample(list(queries),len(queries)):
            sql,expected=queries[name]
            first=orders[name][r] if r>=0 else rng.randrange(2)
            for enabled in (first,1-first):
                seq+=1
                token=seq*2+enabled
                set_trial(token)
                start=time.monotonic_ns()
                rows,s=query(sql)
                ms=(time.monotonic_ns()-start)/1e6
                check(rows==expected,[sql,rows])
                check(not s.get('spilledBytes',0),'spill')
                check(s['processedRows']==11796480, s)
                rec=dict(fork=fork,case=name,pair=r,patched_first=first,enabled=enabled,token=token,
                         client_ms=round(ms,3),server_ms=s['elapsedTimeMillis'],cpu_ms=s['cpuTimeMillis'],
                         bytes=s['physicalInputBytes'],exchange=s['internalNetworkInputBytes'])
                print(json.dumps(rec,separators=(',',':')), flush=True)
        if r in [-1,11,23]:
            print('Paired',fork,'round',r,'ok', file=sys.stderr)
if __name__=='__main__':main()
