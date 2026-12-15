#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source config.sh
VOLUME=$(cat build/volume)
test "$(docker volume inspect --format '{{index .Labels "trino.jit"}}' "$VOLUME")" = study1215
mkdir -p runs
id=''
stop_server() {
 if [[ -n "$id" ]]; then docker stop -t 5 "$id" >/dev/null || true; id=''; fi
}
trap stop_server EXIT
for item in "$@"; do
 mode=${item%-*}
 fork=${item##*-}
 prefix=runs/$item
 if [[ -f "$prefix.done" ]]; then continue; fi
 flags='-XX:+UnlockDiagnosticVMOptions -XX:CompileCommand=PrintInlining,io.trino.operator.FlatGroupByHash$GetNonDictionaryGroupIdsWork::process'
 case "$mode" in
   default) ;;
   c1) flags="$flags -XX:TieredStopAtLevel=1";;
   inline)
     for method in putIfAbsent getIndex matchInVector valueIdentical; do
       flags="$flags -XX:CompileCommand=inline,io.trino.operator.FlatHash::$method"
     done;;
   *) exit 2;;
 esac
 echo "Starting $item"
 { cat build/jvm.config; echo; printf "%s\n" $flags; } > "$prefix.jvm"
 id=$(docker run -d --rm --network none --cpus 4 --memory 3g -v "$PWD/$prefix.jvm:/etc/trino/jvm.config:ro" -v "$VOLUME:/tmp/bench:ro" -v "$PWD/lake.properties:/etc/trino/catalog/lake.properties:ro" "$TRINO")
 for n in {1..120}; do
   if docker exec "$id" curl -fsS http://127.0.0.1:8080/v1/info 2>/dev/null | grep -q '"starting":false'; then break; fi
   if [[ "$n" = 120 ]] || ! docker inspect "$id" >/dev/null; then docker logs --tail 20 "$id"; exit 1; fi
   sleep 1
 done
 docker run --rm --network "container:$id" --memory 256m --cpus 1 -v "$PWD:/lab:ro" -w /lab "$CLIENT" python -Bu run.py "$mode" "$fork" > "$prefix.jsonl"
 docker exec -e JAVA_TOOL_OPTIONS= "$id" jcmd 1 Compiler.codelist | grep -E 'FlatHash\.|GetNonDictionaryGroupIdsWork|PageProjectionWork|AggregationLoop|AbstractIntType.getLong|LongArrayBlockBuilder.writeLong' | cut -d' ' -f1-4 > "$prefix.code"
 docker exec -e JAVA_TOOL_OPTIONS= "$id" jcmd 1 VM.flags -all | grep -E 'TieredStopAtLevel|TieredCompilation|CompileThresholdScaling|CICompilerCount |UseG1GC' > "$prefix.flags"
 docker logs "$id" 2>&1 | grep -E 'CompileCommand:|FlatHash::|FlatHashStrategy.*::valueIdentical|CompileCommand error' > "$prefix.inlining"
 stop_server
 touch "$prefix.done"
done
