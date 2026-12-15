#!/usr/bin/env bash
# Run on a quiet machine. Archived results stay under ../results.
set -euo pipefail
cd "$(dirname "$0")"
source config.sh
mkdir -p build runs
if [[ -d build/compare ]]; then
    previous=$(mktemp -d "$PWD/build/previous.XXXXXX")
    mv build/compare "$previous/"
    echo "Earlier results saved under $previous"
fi
mkdir build/compare
bash verify.sh
bash build.sh 2>&1 | tee build/compare/build.log
VOLUME=$(docker volume create --label trino.match=threeway)
export VOLUME
drop_test_data(){
    if [[ -n "$VOLUME" ]] && [[ "$(docker volume inspect --format '{{index .Labels "trino.match"}}' "$VOLUME")" = threeway ]]; then
        docker volume rm "$VOLUME"
    fi
}
trap drop_test_data EXIT
bash dataset.sh
bash bigdata.sh
bash widedata.sh
docker run --rm --network none -v "$VOLUME:/bench:ro" "$CLIENT" sh -c 'sha256sum /bench/many/*.parquet /bench/wide/*.parquet /bench/dispersed/*.parquet' > build/compare/parquet.sha256
python3 -Bu three_way.py 2>&1 | tee build/compare/progress.log
python3 three_summary.py build/compare
bash three_validate.sh
docker run --rm --network none -v "$VOLUME:/bench:ro" -v "$PWD/build/compare/parquet.sha256:/inputs.sha256:ro" "$CLIENT" sha256sum -c /inputs.sha256 > build/compare/inputs-rechecked.txt
python3 three_summary.py build/compare --check
