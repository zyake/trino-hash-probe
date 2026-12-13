#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source config.sh
: "${VOLUME:?Missing VOLUME}"
directory=many
prefix=''
if [[ "${1:-}" = wide ]]; then directory=wide; prefix=wide-; fi
mkdir -p runs build
python3 trace.py
docker run --rm --network none --memory 2g --cpus 2 --entrypoint bash -v "$PWD:/lab:ro" -v "$PWD/build:/out" -e MAIN "$TRINO" -ec '
  javac -g -parameters -proc:none -cp "/usr/lib/trino/lib/*" -d /tmp/versions /lab/build/trace/FlatHash.java /lab/guarded/FlatGroupByHash.java
  cp "$MAIN" /tmp/trace.jar
  chmod u+w /tmp/trace.jar
  jar --update --file /tmp/trace.jar -C /tmp/versions .
  cp /tmp/trace.jar /out/trace.jar
'
echo "SET threads=3; SET memory_limit='1900MB'; COPY (SELECT customer_id,sum(cents),count(*) FROM read_parquet('/bench/$directory/*.parquet') GROUP BY customer_id ORDER BY customer_id) TO '/bench/${prefix}oracle.csv' (FORMAT CSV,HEADER false);" | docker run --rm -i --network none --memory 3g --cpus 4 -v "$VOLUME:/bench" "$DUCK" /duckdb -bail
docker run --rm --network none -v "$VOLUME:/bench:ro" "$CLIENT" sha256sum /bench/${prefix}oracle.csv > "runs/${prefix}oracle.sha256"
id=''
stop_own_server(){
 if [[ -n "$id" ]]; then
   docker stop -t 10 "$id" >/dev/null || true
   id=''
 fi
}
trap stop_own_server EXIT
for mode in trace original guarded; do
 echo "Checking $mode"
 id=$(docker run -d --rm --network none --cpus 4 --memory 3g -v "$VOLUME:/tmp/bench:ro" -v "$PWD/lake.properties:/etc/trino/catalog/lake.properties:ro" -v "$PWD/build/$mode.jar:$MAIN:ro" "$TRINO")
 for n in {1..100}; do
   if docker exec "$id" curl -fsS http://127.0.0.1:8080/v1/info 2>/dev/null | grep -q '"starting":false'; then break; fi
   if [[ "$n" = 100 ]]; then docker logs --tail 30 "$id"; exit 1; fi
   sleep 1
 done
 docker run --rm --network "container:$id" --memory 512m --cpus 1 -v "$PWD:/lab:ro" -w /lab "$CLIENT" python -Bu diagnostic.py "$mode" "$directory"
 if [[ "$mode" = trace ]]; then
   echo groups,capacity,probe_rows,early_rows > "runs/${prefix}capacity.csv"
   docker logs "$id" 2>&1 | grep -Eo 'PROBE_TABLE_[0-9,]+' | cut -d_ -f3 >> "runs/${prefix}capacity.csv"
 fi
 stop_own_server
done
