# Reproducing the results

Run commands from the root of this repository. The [report](REPORT.md) describes the workloads, measurements and limitations.

## Check the archive offline

Use Python 3.10 or newer, Bash and Git. No Python packages, containers or cloud credentials are needed.

```sh
python3 check.py
```

The checker works in a temporary directory. It applies both patches to the two upstream files, checks all six Java source hashes, rebuilds the CSVs from the captured trials, checks both large-query result logs against the DuckDB digests, and recreates the README figure. The archived digests establish what the recorded checks found. Run the Docker experiment to regenerate them from the data.

## Run the experiment in Docker

Allow at least four CPUs, enough memory for a 3 GiB Trino container plus its client, and several GB of disk space. The recorded run used Linux ARM64 containers on macOS. The [image configuration](benchmark/config.sh) pins Trino and DuckDB by digest. The lightweight HTTP client uses the Python 3.13 Alpine tag.

```sh
bash benchmark/replay.sh
```

The runner creates synthetic data on a dedicated Docker volume. Each Trino server runs in an isolated network namespace shared with its client. No ports are published. On exit the runner stops its own servers and removes its temporary data volume. Generated Java files, jars and local results stay under `benchmark/`. Repeating the run overwrites local benchmark outputs. The archived [results](results/) stay separate.

To compile and run just the Java correctness checks, use these commands.

```sh
bash benchmark/verify.sh
bash benchmark/build.sh
bash benchmark/test.sh
```

The build recompiles the two affected Java classes and their nested classes against the upstream distribution. The tests exercise group IDs and hash-table growth. This is a focused test harness. For a production change, also run the upstream Trino test suite.

## Apply a patch to Trino

The two alternatives each apply to a clean checkout of [tag 484](https://github.com/trinodb/trino/tree/484). Start from the root of this repository and set `TRINO` to the path of that separate checkout.

```sh
TRINO=/path/to/trino-484
PATCH="$PWD/patches/trino-484-guarded.patch"
git -C "$TRINO" apply --check "$PATCH"
git -C "$TRINO" apply "$PATCH"
```

Use `trino-484-prefetch.patch` instead to test unconditional early reads. Apply only one patch per checkout. Both patches leave the Trino session settings and query planner unchanged. Rebuild the checkout before testing.

## What the scripts do

| Stage | Implementation | Published evidence |
|---|---|---|
| Standalone Java checks | [ProbeChecks](benchmark/ProbeChecks.java) and [LargeChecks](benchmark/LargeChecks.java) | [Test log](results/tests.log) |
| Independent servers | [Original, patched, patched, original](benchmark/servers.sh) | [Trial summary](results/summary.csv) |
| Isolated lookups | [Paired probes](benchmark/ProbePairs.java) and [size sweep](benchmark/ScalePairs.java) | [Raw scale trials](results/runs/scale.csv) |
| 100k groups and SUM | [Paired SQL runner](benchmark/run_paired.py) | [Paired summary](results/paired.csv) |
| 3.2M and 6.4M groups | [High-cardinality SQL runner](benchmark/run_large.py) | [Latency, CPU and bytes](results/large.csv) |
| Untimed diagnostics | [Capacity counters](benchmark/trace.py) and [result checks](benchmark/diagnostic.py) | [3.2M checks](results/diagnostic.log) and [6.4M checks](results/wide-diagnostic.log) |

The paired SQL harness uses a [benchmark-only switch](benchmark/switch.py). The client atomically replaces a trial number between serial statements before timing starts. Each new hash table reads that number once. Its low bit selects the treatment. The recorded mode logs let the analysis confirm which trials constructed hash tables. Both arms pay the same switch overhead. Neither source patch includes the switch or the tracing code.

In the raw files, negative rounds or pairs indicate warm-up. SQL times are milliseconds. Each Java sample reports nanoseconds for the whole batch of 1,048,576 rows. Paired percentage changes are the median of individual on/off changes. The ratio of separate medians is reported in its own column.

After a full replay, recompute local results and generate a fresh chart with

```sh
bash benchmark/analyze.sh
python3 docs/plot.py benchmark/paired.csv > benchmark/build/lookup-time.svg
```
