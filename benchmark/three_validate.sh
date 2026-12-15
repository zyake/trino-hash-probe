#!/usr/bin/env bash
# Untimed, with the same read-only benchmark inputs as the timed runs.
set -euo pipefail
cd "$(dirname "$0")"
source config.sh
: "${VOLUME:?Missing benchmark volume}"
out=build/compare
mkdir -p "$out/plans"
for table in dispersed many wide; do
  echo "Checking DuckDB groups for $table"
  sql="SELECT customer_id,sum(cents),count(*) FROM read_parquet('/bench/$table/*.parquet') GROUP BY customer_id ORDER BY customer_id"
  echo "SET threads=4; SET memory_limit='2GB'; COPY ($sql) TO '/bench/groups-$table.csv' (FORMAT CSV, HEADER false);" |
      docker run --rm -i --network none --cpus=4 --memory=3g -v "$VOLUME:/bench" "$DUCK" /duckdb -bail
  echo "SET threads=4; SET memory_limit='2GB'; CREATE VIEW $table AS FROM read_parquet('/bench/$table/*.parquet'); EXPLAIN SELECT customer_id,sum(cents) AS revenue FROM $table GROUP BY customer_id ORDER BY revenue DESC, customer_id LIMIT 10;" |
      docker run --rm -i --network none --cpus=4 --memory=3g -v "$VOLUME:/bench:ro" "$DUCK" /duckdb -bail > "$out/plans/duckdb-$table.txt"
done
docker run --rm --network none -v "$VOLUME:/bench:ro" "$CLIENT" sh -c 'sha256sum /bench/groups-*.csv; wc -l /bench/groups-*.csv' > "$out/duckdb-checks.txt"
id=''
stop_test_server(){
    if [[ -n "$id" ]]; then
        docker stop -t 5 "$id" >/dev/null || true
        id=''
    fi
}
trap stop_test_server EXIT
for mode in original guarded; do
  echo "Checking $mode"
  id=$(docker run -d --rm --network none --cpus 4 --memory 3g -v "$VOLUME:/tmp/bench:ro" -v "$PWD/lake.properties:/etc/trino/catalog/lake.properties:ro" -v "$PWD/build/$mode.jar:$MAIN:ro" "$TRINO")
  for n in {1..100}; do
    if docker exec "$id" curl -fsS http://127.0.0.1:8080/v1/info 2>/dev/null | grep -q '"starting":false'; then break; fi
    if [[ "$n" = 100 ]]; then docker logs --tail 30 "$id"; exit 1; fi
    sleep 0.5
  done
  docker run --rm --network "container:$id" --memory 512m --cpus 1 -v "$PWD:/lab:ro" -w /lab "$CLIENT" python -Bu three_validate.py "$mode" > "$out/$mode-groups.tmp"
  stop_test_server
done
python3 - <<'PY'
from pathlib import Path
import csv,json
out=Path('build/compare')
items=[s.split() for s in (out/'duckdb-checks.txt').read_text().splitlines()]
records=[]
for mode in ('original','guarded'):
    for line in (out/f'{mode}-groups.tmp').read_text().splitlines():
        record=json.loads(line)
        plan=record.pop('plan')
        table=record['table']
        (out/'plans'/f'{mode}-{table}.txt').write_text(plan)
        if record['engine']!=mode:
            raise ValueError(record)
        records.append(record)
for table,count in [('dispersed',100000),('many',3200000),('wide',6400000)]:
    key=f'/bench/groups-{table}.csv'
    found={r['engine']:r for r in records if r['table']==table}
    if set(found)!={'original','guarded'} or found['guarded']['sha256']!=found['original']['sha256']:
        raise ValueError(table)
    h=found['guarded']['sha256']
    if [h,key] not in items or [str(count),key] not in items:
        raise ValueError((table,key,h))
    records.append(dict(engine='duckdb',table=table,groups=count,sha256=h))
    print('All three match',table,count,h)
with (out/'groups.csv').open('w',newline='') as handle:
    writer=csv.DictWriter(handle,fieldnames=['engine','table','groups','sha256'],lineterminator='\n')
    writer.writeheader()
    writer.writerows(records)
PY
