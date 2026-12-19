#!/usr/bin/env bash
set -euo pipefail
source config.sh
V=$(cat build/volume)
test "$(docker volume inspect --format '{{index .Labels "trino.lookup"}}' "$V")" = groupstudy
docker run --rm --network none -v "$V:/choice" "$CLIENT" python -c 'open("/choice/mode","w").write("0")'
id=''
stop_server(){ if [[ -n "$id" ]]; then docker stop -t 6 "$id" >/dev/null || true; id=''; fi; }
trap stop_server EXIT
for item in "$@"; do
 mode=${item%-*}
 fork=${item##*-}
 echo "Start $item"
 id=$(docker run --rm -d --network none --cpus 4 --memory 3g -v "$V:/tmp/bench:ro" -v "$PWD/lake.properties:/etc/trino/catalog/lake.properties:ro" -v "$PWD/build/$mode.jar:$MAIN:ro" "$TRINO")
 docker logs --follow "$id" >build/"$item".log 2>&1 &
 for n in {1..115}; do
   if docker exec "$id" curl -fsS http://127.0.0.1:8080/v1/info 2>/dev/null | grep -q '"starting":false'; then break; fi
   if [[ "$n" = 115 ]] || ! docker inspect "$id" >/dev/null 2>&1;then tail -15 build/"$item".log;exit 1;fi
   sleep 1
 done
 docker run --rm --network "container:$id" --memory 512m --cpus 1 -v "$PWD:/lab:ro" -v "$V:/choice" -w /lab "$CLIENT" python -Bu run.py "$mode" "$fork" >runs/"$item".jsonl
 stop_server
 grep -Eo 'TRIAL_[0-9]+' build/"$item".log >runs/"$item".tokens
 if [[ "$mode" = trace ]]; then grep -Eo 'MEASURE_[0-9a-z,]+' build/"$item".log |cut -c9- >runs/"$item".csv;fi
 echo "Done $item"
done
