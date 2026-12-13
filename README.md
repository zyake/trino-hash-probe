# Early hash-table reads in Trino 484

**Can a DuckDB-style pass over upcoming buckets make Trino's `GROUP BY` faster?** In this ARM64 experiment, it helped when each hash table was large. With 100,000 groups, the same pass made isolated lookups slower.

[Read the benchmark report](REPORT.md) · [Inspect the guarded patch](patches/trino-484-guarded.patch) · [Reproduce the results](REPRODUCING.md)

![Median change in lookup time by group count, from 8.6% slower at 100,000 groups to 39.1% faster at 6.4 million.](docs/lookup-time.svg)

The chart measures random lookups of existing INTEGER keys in one prefilled table. A win means the version with early reads took less time in a paired trial. [Raw samples](results/runs/scale.csv) · [Paired statistics](results/paired.csv)

## How much carries through to SQL?

Trino can split one query's groups among several tables. The guarded version runs the extra pass only when an individual table has at least **2,097,152 slots**. The threshold comes from the lookup measurements above.

| Distinct keys | Task concurrency | Final tables | Final probes with early reads | Latency change | CPU time change | Faster pairs |
|---:|---:|---:|---:|---:|---:|---:|
| 3.2M | 1 | 1 × 3.2M keys | 91.9% | −16.0% | −14.8% | 24/24 |
| 3.2M | 4 | 4 × ~800k keys | 0% | −3.5% | −0.7% | 13/24 |
| 6.4M | 4 | 4 × ~1.6M keys | 62.5% | −6.2% | −8.4% | 16/24 |

Each row summarizes 24 randomized pairs of full queries over 12.8 million synthetic rows in two JVMs. Negative percentages mean less time. Coverage comes from separate, untimed [capacity traces](results/runs/capacity.csv).

At four-way concurrency with 3.2M keys, the guard skipped the entire pass. The observed difference there reflects run-to-run variation. At 6.4M keys, latency improved in 10 of 12 pairs in one JVM and 6 of 12 in the other. **Keep the parallelism.** The four-way baseline completed the 3.2M-key query faster than the optimized single-table run.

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

This offline check applies both patches to the bundled upstream files, verifies source fingerprints, rebuilds the summaries and chart, and checks the recorded result digests. The [Docker instructions](REPRODUCING.md) explain how to run fresh queries and correctness tests.

## Scope

Independent experiment on one local ARM64 host with a four-CPU quota and a 3 GiB Trino container. DuckDB generated the data and reference answers. All timed SQL comparisons are between Trino variants. Results depend on the machine, key distribution, JVM and parallelism. The cutoff is experimental.

The repository includes the two relevant source files from [Trino 484](https://github.com/trinodb/trino/tree/484/core/trino-main/src/main/java/io/trino/operator) with their original headers. See [Apache License 2.0](LICENSE).
