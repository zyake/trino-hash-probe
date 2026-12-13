#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source config.sh
: "${VOLUME:?Use the benchmark volume}"
docker run --rm --network none -v "$VOLUME:/bench" "$CLIENT" mkdir -p /bench/wide
docker run --rm -i --network none --memory 3g --cpus 4 -v "$VOLUME:/bench" "$DUCK" /duckdb -bail -csv -noheader < wide.sql > runs/wide-reference.csv
grep -q '^12800000,6400000,' runs/wide-reference.csv
cat runs/wide-reference.csv
