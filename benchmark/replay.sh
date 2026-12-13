#!/usr/bin/env bash
# Run from a fresh copy. Existing raw trials and summaries in this copy will be replaced.
set -euo pipefail
cd "$(dirname "$0")"
source config.sh
mkdir -p build runs
bash verify.sh
bash build.sh 2>&1 | tee build.log
bash test.sh 2>&1 | tee tests.log
VOLUME=$(docker volume create --label trino.probe=replay)
export VOLUME
cleanup_probe_data(){
 if [[ -n "$VOLUME" ]] && [[ "$(docker volume inspect --format '{{index .Labels "trino.probe"}}' "$VOLUME")" = replay ]]; then
   docker volume rm "$VOLUME"
 fi
}
trap cleanup_probe_data EXIT
bash dataset.sh
cp build/checks.txt runs/checks.txt
bash servers.sh 2>&1 | tee servers.log
python3 summary.py
bash micro.sh
bash paired.sh 2>&1 | tee paired.log
bash scale.sh
python3 pairs_summary.py
bash bigdata.sh
bash large.sh
bash large.sh default
bash widedata.sh
bash large.sh wide
python3 large_summary.py
bash diagnostic.sh 2>&1 | tee diagnostic.log
bash diagnostic.sh wide 2>&1 | tee wide-diagnostic.log
