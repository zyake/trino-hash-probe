#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source config.sh
: "${VOLUME:?Missing VOLUME}"
mkdir -p runs
id=''
stop_own_server(){
 if [[ -n "$id" ]]; then
   docker stop -t 10 "$id" >/dev/null || true
   id=''
 fi
}
trap stop_own_server EXIT
for i in 1 2 3 4; do
 if [[ "$i" = 1 || "$i" = 4 ]]; then mode=original; else mode=patched; fi
 echo "Starting $i $mode"
 id=$(docker run -d --rm --network none --cpus 4 --memory 3g -v "$VOLUME:/tmp/bench:ro" -v "$PWD/lake.properties:/etc/trino/catalog/lake.properties:ro" -v "$PWD/build/$mode.jar:$MAIN:ro" "$TRINO")
 for n in {1..100}; do
   if docker exec "$id" curl -fsS http://127.0.0.1:8080/v1/info 2>/dev/null | grep -q '"starting":false'; then break; fi
   if [[ "$n" = 100 ]]; then docker logs --tail 30 "$id"; exit 1; fi
   sleep 1
 done
 docker exec "$id" javap -classpath "$MAIN" io.trino.operator.FlatHash > "runs/$i-api.txt"
 if [[ "$mode" = patched ]]; then grep -q prefetchFirstBuckets "runs/$i-api.txt"; else ! grep -q prefetchFirstBuckets "runs/$i-api.txt" || exit 2; fi
 docker run --rm --network "container:$id" --memory 256m --cpus 1 -v "$PWD:/lab:ro" -w /lab "$CLIENT" python -Bu run_trials.py "$mode" "$i" >"runs/$i.jsonl"
 docker exec "$id" jcmd 1 Compiler.codelist | grep 'io.trino.operator.FlatHash\.' | cut -d' ' -f1-4 > "runs/$i-jit.txt" || true
 stop_own_server
done
echo 'All four runs complete'
