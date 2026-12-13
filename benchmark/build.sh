#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source config.sh
mkdir -p build
docker run --rm --network none --memory 2g --cpus 2 --entrypoint bash -v "$PWD:/lab:ro" -v "$PWD/build:/out" -e MAIN "$TRINO" -ec '
  java -version
  for mode in original patched guarded; do
    javac -g -parameters -proc:none -cp "/usr/lib/trino/lib/*" -d /tmp/$mode /lab/$mode/*.java
    cp "$MAIN" /tmp/$mode.jar
    chmod u+w /tmp/$mode.jar
    jar --update --file /tmp/$mode.jar -C /tmp/$mode .
    javap -classpath /tmp/$mode.jar -c -p io.trino.operator.FlatHash > /out/$mode.bytecode
    cp /tmp/$mode.jar /out/$mode.jar
  done
'
grep -q 'void prefetchFirstBuckets' build/patched.bytecode
if grep -q 'void prefetchFirstBuckets' build/original.bytecode; then echo "Baseline contains modified code"; exit 1; fi
grep -q 'void prefetchFirstBuckets' build/guarded.bytecode
echo 'All three jars built and inspected'
