#!/usr/bin/env bash
set -euo pipefail
source config.sh
docker run --rm --network none --memory 2g --cpus 2 --entrypoint bash -v "$PWD:/lab:ro" "$TRINO" -ec '
 javac -g -proc:none -cp "/usr/lib/trino/lib/*" -d /tmp/classes /lab/Locality.java
 echo seed,groups,capacity,round,table_id,order,rows,ns
 for i in 0 1 2;do
 java -Xms1g -Xmx1g -Xbatch -XX:ActiveProcessorCount=2 -cp "/tmp/classes:/usr/lib/trino/lib/*" io.trino.operator.Locality "$i"
 done' >runs/locality.csv
