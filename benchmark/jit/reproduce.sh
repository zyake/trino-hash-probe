#!/usr/bin/env bash
# Leave the archived results untouched. Run from a new scratch directory.
set -euo pipefail
cd "$(dirname "$0")/.."
source config.sh
mkdir -p build
out=$(mktemp -d "$PWD/build/jit.XXXXXX")
cp config.sh client.py queries.json dataset.sh layouts.py generate.sql lake.properties jit/series.sh jit/run.py jit/summarize.py "$out/"
cd "$out"
echo "Output: $out"
mkdir build runs
docker run --rm --network none --entrypoint cat "$TRINO" /etc/trino/jvm.config > build/jvm.config
export VOLUME
VOLUME=$(docker volume create --label trino.jit=study1215)
cleanup() {
 if [[ "$(docker volume inspect --format '{{index .Labels "trino.jit"}}' "$VOLUME")" == study1215 ]] && [[ -z "$(docker ps -aq --filter "volume=$VOLUME")" ]]; then
   docker volume rm "$VOLUME" >/dev/null
 fi
}
trap cleanup EXIT
echo "$VOLUME" > build/volume
bash dataset.sh
bash series.sh default-1 inline-1 c1-1 inline-2 c1-2 default-2 c1-3 default-3 inline-3
python3 summarize.py
