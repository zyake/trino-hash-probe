#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
: "${GIT:=git}"
lab="$PWD"
prefix=core/trino-main/src/main/java/io/trino/operator
mkdir -p build
for mode in patched guarded; do
    patch=trino-484-prefetch.patch
    if [[ "$mode" = guarded ]]; then patch=trino-484-guarded.patch; fi
    scratch=$(mktemp -d "$lab/build/verify.XXXXXX")
    mkdir -p "$scratch/$prefix"
    cp original/*.java "$scratch/$prefix/"
    (
        cd "$scratch"
        export GIT_CEILING_DIRECTORIES="$lab/build"
        "$GIT" apply --check "$lab/../patches/$patch"
        "$GIT" apply "$lab/../patches/$patch"
    )
    mkdir -p "$mode"
    for file in FlatHash.java FlatGroupByHash.java; do
        if [[ ! -e "$mode/$file" ]]; then cp "$scratch/$prefix/$file" "$mode/$file"; fi
        cmp "$scratch/$prefix/$file" "$mode/$file"
    done
    echo "$mode passed git apply --check, git apply and both source comparisons"
done
python3 - <<'PY'
import hashlib
from pathlib import Path
for item in Path('SOURCES.sha256').read_text().splitlines():
    expected,name=item.split()
    if hashlib.sha256(Path(name).read_bytes()).hexdigest()!=expected:
        raise ValueError(name+' differs from the tested source')
print('All six source hashes match')
PY
