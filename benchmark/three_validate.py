"""Check every group and capture a separate plan outside the timed runs."""
import hashlib
import json
import sys
import urllib.request
from client import query

MODE = sys.argv[1]


def ordered_result(table, groups):
    h = hashlib.sha256()
    count = 0
    sql = f"SELECT customer_id,sum(cents),count(*) FROM {table} GROUP BY customer_id ORDER BY customer_id"
    headers = {'X-Trino-User':'bench','X-Trino-Catalog':'lake','X-Trino-Schema':'bench'}
    req = urllib.request.Request('http://127.0.0.1:8080/v1/statement',headers=headers,data=sql.encode())
    while req:
        with urllib.request.urlopen(req,timeout=120) as response:
            page = json.load(response)
        if 'error' in page:
            raise RuntimeError(page['error']['message'])
        rows = page.get('data', [])
        if rows:
            h.update(''.join(f'{key},{total},{n}\n' for key,total,n in rows).encode())
            count += len(rows)
        req = page.get('nextUri')
    if count != groups:
        raise ValueError((count, groups))
    return h.hexdigest()


query('CREATE SCHEMA IF NOT EXISTS lake.bench')
if query("SHOW SESSION LIKE 'task_concurrency'")[0][0][1] != '4':
    raise ValueError("Unexpected Trino concurrency")
for table, groups in [('dispersed',100000),('many',3200000),('wide',6400000)]:
    query(f"CREATE TABLE {table} (customer_id integer, cents integer) WITH (format='PARQUET', external_location='local:///bench/{table}/')")
    query('ANALYZE '+table)
    sql = f"SELECT customer_id,sum(cents) AS revenue FROM {table} GROUP BY customer_id ORDER BY revenue DESC, customer_id LIMIT 10"
    # Save the physical plan without rerunning the timed SQL.
    plan = query('EXPLAIN '+sql)[0][0][0]
    rec = dict(engine=MODE,table=table,groups=groups,sha256=ordered_result(table,groups),plan=plan)
    print(json.dumps(rec),flush=True)
