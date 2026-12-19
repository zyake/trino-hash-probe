#!/usr/bin/env bash
# One fresh directory, one synthetic volume, one active database at a time.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
study=${1:-combined}
case "$study" in
    combined) label=trino.combined; value=combined484 ;;
    lookup) label=trino.lookup; value=groupstudy ;;
    sum) label=trino.framework; value=study1219 ;;
    *) echo 'Expected combined, sum or lookup' >&2; exit 2 ;;
esac
out=$(mktemp -d "$PWD/trino-$study.XXXXXXXX")
echo "Results will remain in $out"
cd "$out"
bash "$here/stage.sh" "$study"
source config.sh
export VOLUME
VOLUME=$(docker volume create --label "$label=$value")
cleanup() {
    if [[ "$(docker volume inspect --format "{{index .Labels \"$label\"}}" "$VOLUME")" == "$value" &&
          -z "$(docker ps -aq --filter "volume=$VOLUME")" ]]; then
        docker volume rm "$VOLUME" >/dev/null
    fi
}
trap cleanup EXIT
echo "$VOLUME" >build/volume
bash dataset.sh
cp build/checks.txt runs/
if [[ $study != sum ]]; then
    docker run --rm --network none -v "$VOLUME:/bench:ro" "$DUCK" /duckdb -csv -noheader -c \
        "SELECT customer_id,sum(cents),count(*) FROM read_parquet('/bench/dispersed/*.parquet') GROUP BY customer_id ORDER BY customer_id" \
        | shasum -a 256 >runs/oracle.txt
fi
case "$study" in
    combined)
        bash compile.sh
        python3 -Bu compare.py
        python3 summarize.py
        ;;
    lookup)
        bash build.sh trace
        bash server.sh trace-1
        bash build.sh timed
        bash server.sh timed-1 timed-2 timed-3
        bash micro.sh
        python3 trace_summary.py
        python3 verify.py
        ;;
    sum)
        bash build.sh
        bash series.sh direct-1 stock-1 direct-2 stock-2 direct-3
        python3 verify.py
        ;;
esac
