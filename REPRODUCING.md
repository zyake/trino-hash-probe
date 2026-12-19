# Reproducing the results

Run commands from the root of this repository. The [report](REPORT.md) describes the workloads, measurements and limitations.

## Check the archive offline

Use Python 3.10 or newer, Bash and Git. No Python packages, containers or cloud credentials are needed.

```sh
python3 check.py
```

The checker works in a temporary directory. It applies both patches to the two upstream files, checks all six Java source hashes, rebuilds the CSVs from the captured trials, checks both large-query result logs against the DuckDB digests, and recreates the README figure. The archived digests establish what the recorded checks found. Run the Docker experiment to regenerate them from the data.

## Verify the instruction comparison

Use `python3 docs/instructions.py --check` to recalculate instruction and cache metrics, the Trino type controls, and the disjoint sample shares from [archived Graviton4 data](results/graviton/README.md). This is an offline calculation. The Docker replay below measures elapsed and container CPU time on the local host.

## Compare Trino JIT settings

`python3 check.py` rebuilds the [JIT summaries](results/jit/) and warm-up figure from the nine archived JVM runs. To repeat the [JIT experiment](JIT.md) with Docker on ARM64, use a quiet host with at least four CPUs, enough memory for a 3 GiB server and a separate client, and several GB of free disk space.

```sh
bash benchmark/jit/reproduce.sh
```

The script creates a new directory under `benchmark/build/` and prints its path. It uses the shared dataset generator, queries and stock Trino image from [config.sh](benchmark/config.sh). It runs the nine JVMs sequentially, removes its temporary containers and data volume, and leaves the measurements in the new directory. Run `python3 summarize.py` inside that directory to rebuild the three CSVs.

## Compare Trino, guarded Trino and DuckDB

[The three-way comparison](THREE_WAY.md) uses two separate Trino builds and the DuckDB CLI. Use a quiet Docker host with at least four CPUs, enough memory for a 3 GiB container and a separate client, and several GB of free disk space. Run from the repository root.

```sh
bash benchmark/three_way.sh
```

The runner recreates the synthetic data and starts the engines one at a time. It saves new timings, query plans and checksums under `benchmark/build/compare/`. An existing comparison directory is moved into a new archive under `benchmark/build/`. The runner stops its containers and removes its own Docker data volume on exit. It does not publish any ports.

Rebuild a chart from your own measurements with

```sh
python3 docs/three_way_plot.py benchmark/build/compare/summary.csv > benchmark/build/compare/latency.svg
```

For an offline check of the captured comparison, run `python3 benchmark/three_summary.py results/three-way --check`. This validates the recorded answers, schedules, counts, digests and summaries. The archived results are independent of fresh runs.

## Run the original Trino patch experiment in Docker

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

## Integer experiments

The [random-key report](OPTIMIZATION.md) separates the combined SQL test, the isolated lookup study, and the SUM-only test. Each command below is independent. Run them one at a time from a clean checkout on an otherwise quiet local ARM64 machine with Docker, Python 3.10+, Bash, Git and shasum. Allow disk space for the pinned database images, synthetic files and per-run output. Git must be available as `git`, or set `GIT` to its executable path.

```sh
# Main comparison with unmodified Trino 484 and DuckDB 2.0.1
bash benchmark/integer/replay.sh combined

# Instrumented trace, randomized lookup implementations and stock locality test
bash benchmark/integer/replay.sh lookup

# Direct SUM control with explicit casts in the same JVM
bash benchmark/integer/replay.sh sum
```

Each command prints the name of a new directory, uses a separate labeled volume for the synthetic files and removes that volume on normal exit. The output directory retains logs, a temporary JAR and the summary files. Use a disposable checkout or a directory outside your checkout for new runs. For an external output directory, invoke the script by its absolute path. The script uses no AWS resources. Docker may pull the [configured images](benchmark/config.sh).

The [staging script](benchmark/integer/stage.sh) applies [the patch](patches/trino-484-integer.patch) to the bundled Trino 484 sources for the combined and SUM tests. The lookup study [generates separate diagnostic and timing builds](benchmark/integer/lookup/generate.py). The stock engine in the combined study runs the original image without a replacement JAR. The two modified server processes select the packed and bounded dense paths using JVM system property `bench.lookup` values 4 and 5. These builds assume the synthetic schema and must stay isolated from general SQL.

For a local check of the published results without running Docker, use `python3 benchmark/integer/check.py`. It stages each study in a temporary directory, checks the generated source hashes against the tested files, validates the archived query results and regenerates the timing summaries and chart. The repository-wide `python3 check.py` includes these checks.
