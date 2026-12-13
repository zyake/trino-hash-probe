#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source config.sh
: "${VOLUME:?Missing VOLUME}"
series=large
if [[ "${1:-}" = default ]]; then series=default; fi
if [[ "${1:-}" = wide ]]; then series=wide; fi
mkdir -p runs build
python3 switch.py
docker run --rm --network none --memory 2g --cpus 2 --entrypoint bash -v "$PWD:/lab:ro" -v "$PWD/build:/out" -e MAIN "$TRINO" -ec '
  javac -g -parameters -proc:none -cp "/usr/lib/trino/lib/*" -d /tmp/versions /lab/guarded/FlatHash.java /lab/build/switch/FlatGroupByHash.java
  cp "$MAIN" /tmp/large.jar
  chmod u+w /tmp/large.jar
  jar --update --file /tmp/large.jar -C /tmp/versions .
  cp /tmp/large.jar /out/large.jar
'
docker run --rm --network none -v "$VOLUME:/choice" "$CLIENT" python -c 'open("/choice/mode","w").write("00000000")'
id=''
stop_own_server(){
 if [[ -n "$id" ]]; then
   docker stop -t 10 "$id" >/dev/null || true
   id=''
 fi
}
trap stop_own_server EXIT
for i in 1 2; do
 echo "Starting $i with large table"
 id=$(docker run -d --rm --network none --cpus 4 --memory 3g -v "$VOLUME:/tmp/bench:ro" -v "$PWD/lake.properties:/etc/trino/catalog/lake.properties:ro" -v "$PWD/build/large.jar:$MAIN:ro" "$TRINO")
 for n in {1..100}; do
   if docker exec "$id" curl -fsS http://127.0.0.1:8080/v1/info 2>/dev/null | grep -q '"starting":false'; then break; fi
   if [[ "$n" = 100 ]]; then docker logs --tail 30 "$id"; exit 1; fi
   sleep 1
 done
 docker run --rm --network "container:$id" --memory 256m --cpus 1 -v "$PWD:/lab:ro" -v "$VOLUME:/choice" -w /lab "$CLIENT" python -Bu run_large.py "$i" "$series" >"runs/$series-$i.jsonl" 2>"runs/$series-$i-plan.txt"
 docker exec "$id" jcmd 1 Compiler.codelist | grep 'io.trino.operator.FlatHash\.' | cut -d' ' -f1-4 > "runs/$series-$i-jit.txt" || true
 docker logs "$id" 2>&1 | grep -Eo 'PROBE_TRIAL_[0-9]+' > "runs/$series-$i-modes.txt" || true
 stop_own_server
done
