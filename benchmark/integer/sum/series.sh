#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source config.sh
VOLUME=$(cat build/volume)
test "$(docker volume inspect --format '{{index .Labels "trino.framework"}}' "$VOLUME")" = study1219
mkdir -p runs
id=''
stop_server(){
 if [[ -n "$id" ]];then docker stop -t 5 "$id" >/dev/null || true;id='';fi
}
trap stop_server EXIT
for item in "$@";do
 mode=${item%-*}
 fork=${item##*-}
 prefix=runs/$item
 if [[ -e "$prefix.done" ]];then continue;fi
 extra=()
 if [[ $mode = direct ]]; then extra=(-v "$PWD/build/direct.jar:$MAIN:ro"); else test "$mode" = stock; fi
 echo "Starting $item"
 id=$(docker run -d --rm --network none --cpus 4 --memory 3g ${extra[@]+"${extra[@]}"} -v "$VOLUME:/tmp/bench:ro" -v "$PWD/lake.properties:/etc/trino/catalog/lake.properties:ro" "$TRINO")
 docker logs -f "$id" >build/"$item".log 2>&1 &
 for n in {1..110}; do
   if docker exec "$id" curl -fsS http://127.0.0.1:8080/v1/info 2>/dev/null | grep -q '"starting":false'; then break; fi
   if [[ "$n" = 110 ]] || ! docker inspect "$id" >/dev/null 2>&1;then tail -22 build/"$item".log;exit 1;fi
   sleep 1
 done
 docker run --rm --network "container:$id" --memory 256m --cpus 1 -v "$PWD:/lab:ro" -w /lab "$CLIENT" python -Bu test.py "$mode" "$fork" > "$prefix.jsonl"
 docker exec "$id" jcmd 1 Compiler.codelist | grep -E 'PageProjectionWork|AggregationLoop|BigintSumAggregation.sum|FlatHash.valueIdentical' |cut -d' ' -f1-4 > "$prefix.code"
 stop_server
 touch "$prefix.done"
done
