"""Untimed checks. Log table capacities separately, then check all groups against DuckDB."""
from pathlib import Path
import sys, json, urllib.request as net, hashlib, csv
from client import query
from run_trials import check

wide=len(sys.argv)>2 and sys.argv[2]=='wide'
def validate_all(expected):
    h=hashlib.sha256()
    n=0
    sql='SELECT customer_id,sum(cents),count(*) FROM many GROUP BY customer_id ORDER BY customer_id'
    headers={'X-Trino-User':'bench','X-Trino-Catalog':'lake','X-Trino-Schema':'bench','X-Trino-Session':'task_concurrency=4' if wide else 'task_concurrency=1'}
    req=net.Request('http://127.0.0.1:8080/v1/statement',headers=headers,data=sql.encode())
    while req:
        with net.urlopen(req,timeout=120) as res: page=json.load(res)
        if 'error' in page: raise RuntimeError(page['error']['message'])
        rows=page.get('data',[])
        if rows:
            h.update(''.join(f'{key},{total},{count}\n' for key,total,count in rows).encode())
            n+=len(rows)
        req=page.get('nextUri')
    check(n==(6400000 if wide else 3200000) and h.hexdigest()==expected, (n,h.hexdigest(),expected))
    print('All',n,'ordered group rows match DuckDB SHA-256',h.hexdigest(),flush=True)

mode=sys.argv[1]
query('CREATE SCHEMA IF NOT EXISTS lake.bench')
for table in ['many','dispersed']:
    directory='wide' if wide and table=='many' else table
    query(f"CREATE TABLE {table} (customer_id integer, cents integer) WITH (format='PARQUET', external_location='local:///bench/{directory}/')")
    query('ANALYZE '+table)
if mode=='trace':
    with open('runs/wide-reference.csv' if wide else 'runs/large-reference.csv') as f:
        totals,*big=[list(map(int,r)) for r in csv.reader(f)]
    cases=[('dispersed',None,json.loads(Path('queries.json').read_text())['group'][1]),
                                  ('many',None,big),('many','task_concurrency=1',big)]
    if wide: cases=[('many',None,big)]
    for table,option,expected in cases:
        rows,_=query(f'SELECT customer_id,sum(cents) AS revenue FROM {table} GROUP BY customer_id ORDER BY revenue DESC,customer_id LIMIT 10',option)
        check(rows==expected,rows)
        print(table,option,'OK',flush=True)
else:
    validate_all(Path('runs/wide-oracle.sha256' if wide else 'runs/oracle.sha256').read_text().split()[0])
