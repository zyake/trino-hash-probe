#!/usr/bin/env bash
# Stage an experiment in a fresh working directory. No Docker or network access.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
bench=$(cd "$here/.." && pwd)
case "${1:-}" in
    combined|sum|lookup) study=$1 ;;
    *) echo 'Expected combined, sum or lookup' >&2; exit 2 ;;
esac
mkdir build runs
cp "$bench"/{config.sh,client.py,queries.json,layouts.py,generate.sql,lake.properties,dataset.sh} .
cp "$here/$study"/* .
if [[ $study == lookup ]]; then
    cp -R "$bench/original" .
    python3 generate.py
    exit 0
fi
op=core/trino-main/src/main/java/io/trino/operator
mkdir -p "build/patch/$op/aggregation" src
cp "$bench"/original/*.java "build/patch/$op/"
cp "$here/BigintSumAggregation.java" "build/patch/$op/aggregation/"
(
    cd build/patch
    export GIT_CEILING_DIRECTORIES="$(cd .. && pwd)"
    "${GIT:-git}" apply --check "$bench/../patches/trino-484-integer.patch"
    "${GIT:-git}" apply "$bench/../patches/trino-484-integer.patch"
)
cp "build/patch/$op/aggregation/BigintSumAggregation.java" src/
if [[ $study == combined ]]; then
    cp "build/patch/$op"/*.java src/
    cp "$bench/three_client.py" .
fi
