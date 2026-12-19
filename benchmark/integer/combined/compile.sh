#!/usr/bin/env bash
set -euo pipefail
source config.sh
mkdir -p build runs
docker run --rm --network none --cpus 2 --memory 2g -v "$PWD/src:/src:ro" -v "$PWD/build:/out" --entrypoint bash -e MAIN "$TRINO" -ec '
 java -version
 javac -g -parameters -proc:none -cp "/usr/lib/trino/lib/*" -d /tmp/classes /src/*.java
 cp "$MAIN" /tmp/optimized.jar
 chmod u+w /tmp/optimized.jar
 jar --update --file /tmp/optimized.jar -C /tmp/classes .
 javap -c -p -classpath /tmp/optimized.jar io.trino.operator.aggregation.BigintSumAggregation io.trino.operator.FlatHash >/out/bytecode.txt
 cp /tmp/optimized.jar /out/optimized.jar'
grep -q sumInteger build/bytecode.txt
grep -q bench.lookup build/bytecode.txt
cp build/bytecode.txt runs/
