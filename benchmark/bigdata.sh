#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source config.sh
: "${VOLUME:?Use the benchmark volume}"
docker run --rm --network none -v "$VOLUME:/bench" "$CLIENT" mkdir -p /bench/many
docker run --rm -i --network none --memory 3g --cpus 4 -v "$VOLUME:/bench" "$DUCK" /duckdb -bail -csv -noheader < big.sql > runs/large-reference.csv
grep -q '^12800000,3200000,' runs/large-reference.csv
cat runs/large-reference.csv
