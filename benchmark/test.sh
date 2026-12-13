#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source config.sh
for mode in original patched guarded; do
 echo "$mode"
 docker run --rm --network none --memory 1500m --cpus 2 -v "$PWD:/lab:ro" -v "$PWD/build/$mode.jar:$MAIN:ro" --entrypoint bash "$TRINO" -ec '
   javac -proc:none -cp "/usr/lib/trino/lib/*" -d /tmp /lab/ProbeChecks.java /lab/LargeChecks.java
   java -ea -cp "/tmp:/usr/lib/trino/lib/*" io.trino.operator.ProbeChecks
   java -ea -Xmx800m -cp "/tmp:/usr/lib/trino/lib/*" io.trino.operator.LargeChecks
 '
done
