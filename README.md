# Trino 484 aggregation performance

**[Why GROUP BY lookups cost so much in Trino 484](ROOT_CAUSES.md)** · [日本語版](ROOT_CAUSES.ja.md)

In the dispersed-key trace, 99.44% of successful lookups finished in the first eight slots. Why were they still expensive? Follow a single key through [#1 dependent memory accesses](ROOT_CAUSES.md#1-dependent-memory-accesses), see how record order changes [#2 cache locality](ROOT_CAUSES.md#2-poor-cache-locality), and compare the alternatives to [#3 generic key representation](ROOT_CAUSES.md#3-generic-key-representation).

**[Random integer keys, direct SUM and the DuckDB comparison](OPTIMIZATION.md)**

On 11.8 million rows with 100,000 dispersed customer IDs, packed keys plus direct INTEGER SUM reduced median grouped latency from **300.8 to 202.4 ms**. DuckDB took **136.5 ms**. The packed prototype beat stock Trino in all three runs. A dense array won one run against packed keys and required a known key range.

![Median GROUP BY and SUM latency with the three process medians for each engine](docs/integer.svg)

A separate [shuffled lookup test](OPTIMIZATION.md#isolate-random-record-access) kept hash slots and collision paths fixed. Aligning the stored records with the probes cut lookup time by 13.5% at 100,000 keys and 22.7% at 800,000 keys. The [experimental patch](patches/trino-484-integer.patch) supports a narrow benchmark workload. It is unsafe for general queries.

[Trial data and plans](results/combined/) · [Randomized lookup evidence](results/lookup/) · [Reproduction instructions](REPRODUCING.md#integer-experiments)

## Earlier experiments

**Can a DuckDB-style pass over upcoming buckets make Trino's `GROUP BY` faster?** In this ARM64 experiment, it helped when each hash table was large. With 100,000 groups, the same pass made isolated lookups slower.

**[DuckDB vs Trino — execution paths and instructions per row](COMPARISON.md)**

On two Graviton4 cores, Trino retired 5.54× as many instructions per input row as DuckDB for a 100k-group aggregation. The comparison report shows where the instructions went, how integer widening affected SUM, and why better cache locality closed only part of the gap.

**[Does HotSpot need help with Trino's hash lookups?](JIT.md)**

Trino's default JIT already inlined three of the four hash methods we tested. Forcing all four inline produced inconsistent results across three pairs of JVMs. In the last ten executions, grouped query medians differed by just **0.5 ms**.

[Three-way timings](THREE_WAY.md) · [Trino patch report](REPORT.md) · [Guarded patch](patches/trino-484-guarded.patch) · [Reproduce the results](REPRODUCING.md)

## Trino vs DuckDB on identical Parquet files

The chart below uses a separate four-CPU local ARM64 run.

![Median SQL query times for the original Trino 484, guarded Trino and DuckDB 2.0.1](docs/three-way.svg)

With 6.4 million groups, median latency fell from **678.2 ms to 654.9 ms** with the guarded patch. DuckDB took **175.8 ms**. The change closed 4.6% of the gap. At 100,000 groups the guarded build was 11.6% slower than original Trino. All three engines returned matching sums and counts across 9.7 million groups.

[Run the three-way benchmark](REPRODUCING.md#compare-trino-guarded-trino-and-duckdb) · [Results and limitations](THREE_WAY.md) · [Raw trials](results/three-way/)

## Isolated Trino lookup performance

![Median change in lookup time by group count, from 8.6% slower at 100,000 groups to 39.1% faster at 6.4 million.](docs/lookup-time.svg)

The chart measures random lookups of existing INTEGER keys in one prefilled table. A win means the version with early reads took less time in a paired trial. [Raw samples](results/runs/scale.csv) · [Paired statistics](results/paired.csv)

## Earlier paired Trino experiment

Trino can split one query's groups among several tables. The guarded version runs the extra pass only when an individual table has at least **2,097,152 slots**. The threshold comes from the lookup measurements above.

| Distinct keys | Task concurrency | Final tables | Final probes with early reads | Latency change | CPU time change | Faster pairs |
|---:|---:|---:|---:|---:|---:|---:|
| 3.2M | 1 | 1 × 3.2M keys | 91.9% | −16.0% | −14.8% | 24/24 |
| 3.2M | 4 | 4 × ~800k keys | 0% | −3.5% | −0.7% | 13/24 |
| 6.4M | 4 | 4 × ~1.6M keys | 62.5% | −6.2% | −8.4% | 16/24 |

Each row summarizes 24 randomized pairs of full queries over 12.8 million synthetic rows in two JVMs. Negative percentages mean less time. Coverage comes from separate, untimed [capacity traces](results/runs/capacity.csv).

At four-way concurrency with 3.2M keys, the guard skipped the entire pass. The observed difference there is consistent with run-to-run variation. At 6.4M keys, latency improved in 10 of 12 pairs in one JVM and 6 of 12 in the other. **Keep the parallelism.** The four-way baseline completed the 3.2M-key query faster than the optimized single-table run.

## What changed?

[DuckDB](https://github.com/duckdb/duckdb/blob/v2.0.1/src/execution/aggregate_hashtable.cpp#L895-L941) reads entry occupancy while preparing a batch of probes. [Trino](https://github.com/trinodb/trino/blob/484/core/trino-main/src/main/java/io/trino/operator/FlatHash.java#L276-L315) already compares eight control bytes together for a single probe. The experiment combines these ideas.

1. Trino hashes up to 1,024 rows as usual.
2. The new loop reads each starting bucket's control byte and group ID. A consistency check consumes the values.
3. Trino probes in the original order. Earlier inserts can change later matches, so the lookup always checks the current table.

The [always-on patch](patches/trino-484-prefetch.patch) isolates the cost of the extra loop. The [guarded patch](patches/trino-484-guarded.patch) skips it for smaller tables. Both use ordinary Java loads. The proposed benefit is overlapping independent memory accesses. Hardware cache counters were outside this experiment.

## Verify the published data

With Python 3.10+, Git and Bash, run the following from the repository root.

```sh
python3 check.py
```

This offline check applies the three experimental patches to the bundled upstream files, verifies source fingerprints, rebuilds the summaries and charts, and checks the recorded result digests. The [Docker instructions](REPRODUCING.md) explain how to run fresh queries and correctness tests.

## Scope

The hardware counters come from a two-core Graviton4 instance. The patch experiments used a separate local ARM64 host with a four-CPU quota and 3 GiB per engine. DuckDB generated the synthetic data and reference answers. The three-way benchmark times both engines in separate processes. The earlier Trino-only experiment alternated the optimization within each JVM. Results depend on the machine, key distribution, JVM and parallelism. The cutoff is experimental.

The repository includes the relevant source files from [Trino 484](https://github.com/trinodb/trino/tree/484/core/trino-main/src/main/java/io/trino/operator) with their original headers. See [Apache License 2.0](LICENSE).
