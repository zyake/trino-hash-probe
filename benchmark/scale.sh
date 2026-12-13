#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source config.sh
mkdir -p build/early runs
python3 - <<'PY'
from pathlib import Path
import re
for p in Path("patched").glob("*.java"):
    Path("build/early","Early"+p.name).write_text(re.sub(r"\b(FlatGroupByHash|FlatHash)\b",r"Early\1",p.read_text()))
PY
docker run --rm --network none --memory 2g --cpus 2 -v "$PWD:/lab:ro" --entrypoint bash "$TRINO" -ec '
  javac -g -parameters -proc:none -cp "/usr/lib/trino/lib/*" -d /tmp/test /lab/original/*.java /lab/build/early/*.java /lab/ProbePairs.java /lab/ScalePairs.java
  echo fork,scenario,groups,capacity,pair,patched_first,rows,original_ns,patched_ns
  for fork in 2 3; do
    java -Xms1g -Xmx1g -Xbatch -XX:ActiveProcessorCount=2 -cp "/tmp/test:/usr/lib/trino/lib/*" io.trino.operator.ScalePairs "$fork"
  done' > runs/scale.csv
