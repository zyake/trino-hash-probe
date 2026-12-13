#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source config.sh
: "${VOLUME:?Use a new volume}"
docker run --rm --network none --cpus 1 --memory 128m -v "$VOLUME:/bench" "$CLIENT" mkdir -p /bench/{customers,sales,dispersed,bygroup,byfile,bykey}
python3 layouts.py | docker run --rm -i --network none --memory 3g --cpus 4 -v "$VOLUME:/bench" "$DUCK" /duckdb -bail -csv > build/checks.txt
test "$(grep -c '^0$' build/checks.txt)" = 4
test "$(grep -c ',16,11796480,96,94395232' build/checks.txt)" = 4
echo 'Data and EXCEPT ALL checks passed'
