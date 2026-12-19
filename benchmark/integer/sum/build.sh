#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source config.sh
mkdir -p build
docker run --rm --network none --cpus 2 --memory 2g -v "$PWD/src:/src:ro" -v "$PWD/build:/out" --entrypoint bash -e MAIN "$TRINO" -ec '
 java -version
 javac -g -parameters -proc:none -cp "/usr/lib/trino/lib/*" -d /tmp/classes /src/BigintSumAggregation.java
 cp "$MAIN" /tmp/direct.jar
 chmod u+w /tmp/direct.jar
 jar --update --file /tmp/direct.jar -C /tmp/classes io/trino/operator/aggregation/BigintSumAggregation.class
 javap -p -c -classpath /tmp/direct.jar io.trino.operator.aggregation.BigintSumAggregation > /out/bytecode.txt
 cp /tmp/direct.jar /out/direct.jar
'
grep -q sumInteger build/bytecode.txt
