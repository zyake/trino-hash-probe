#!/usr/bin/env bash
set -euo pipefail
source config.sh
export KIND="$1"
mkdir -p build runs
python3 generate.py
docker run --rm --network none --cpus 2 --memory 2g -v "$PWD/build:/out" --entrypoint bash -e KIND -e MAIN "$TRINO" -ec '
 java -version
 javac -g -parameters -proc:none -cp "/usr/lib/trino/lib/*" -d /tmp/classes /out/$KIND/*.java
 cp "$MAIN" /tmp/modified.jar
 chmod u+w /tmp/modified.jar
 jar --update --file /tmp/modified.jar -C /tmp/classes .
 cp /tmp/modified.jar /out/$KIND.jar'
