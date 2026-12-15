# Trino 484, guarded Trino and DuckDB 2.0.1

**DuckDB had the lowest median latency in every workload.** With 6.4 million groups, early bucket reads saved Trino 23.3 ms. That closed about **4.6%** of the original 502.4 ms gap to DuckDB. The guarded build still took 3.72 times as long as DuckDB.

![Median query latency. With 6.4 million groups, original Trino took 678.2 ms, guarded Trino 654.9 ms and DuckDB 175.8 ms.](docs/three-way.svg)

[Compare execution paths and CPU instructions on Graviton4](COMPARISON.md)

## Median latency by workload

| Workload | Original Trino | Guarded Trino | DuckDB | Guarded vs original | Guarded / DuckDB |
|---|---:|---:|---:|---:|---:|
| Two SUMs | 54.2 ms | 54.1 ms | 10.0 ms | −0.2% | 5.40× |
| 100k groups | 156.8 ms | 175.0 ms | 62.8 ms | +11.6% | 2.79× |
| 3.2M groups | 588.6 ms | 584.3 ms | 153.1 ms | −0.7% | 3.82× |
| 6.4M groups | 678.2 ms | 654.9 ms | 175.8 ms | −3.4% | 3.72× |

Each cell uses the median of 24 measured queries. Ratios use unrounded times. The two SUMs run in one statement, without grouping. A positive latency change means the guarded build was slower. [Per-process medians and quartiles](results/three-way/summary.csv) · [Ratios and share of the gap closed](results/three-way/comparisons.csv)

## Does the patch help?

| Guarded latency relative to original | Rotation 1 | Rotation 2 | Rotation 3 |
|---|---:|---:|---:|
| Two SUMs | +19.9% | −3.2% | +0.5% |
| 100k groups | +18.3% | +4.5% | +15.5% |
| 3.2M groups | +7.7% | −2.6% | −2.0% |
| 6.4M groups | −3.0% | −6.0% | −3.7% |

**6.4M groups.** The guarded build had a lower median in all three rotations. The two Trino builds received the same median internal exchange input of 152,595,007 bytes and read the same 102,455,662 physical bytes. The [earlier capacity trace](results/runs/wide-capacity.csv) for this workload found that four final tables reached the 2,097,152-slot threshold and that 62.5% of final probes got early reads.

**3.2M groups.** The result changed direction across rotations. With four-way concurrency the [earlier trace](results/runs/capacity.csv) showed about 800k keys per final table, below the cutoff. This run provides no convincing evidence of a speedup at that size.

**100k groups.** The guarded build was slower in all three rotations. This is a regression worth investigating before adopting the patch. The earlier trace showed the extra pass was skipped at this size. Independent JVMs can differ in compilation, scheduling and garbage collection, and even the SUM control varied across rotations. These measurements cannot isolate the cause.

The earlier [patch experiment](REPORT.md) alternated modes inside a JVM and reported the median of paired percentage changes. Here the original and guarded builds run in different JVMs, and the percentage compares pooled medians. Each comparison answers a different question. The three-way measurement includes the full client path and provides a direct DuckDB baseline. Three process rotations on one host are limited evidence for small effects.

## Where the execution paths differ

The [original](results/three-way/plans/original-wide.txt) and [guarded](results/three-way/plans/guarded-wide.txt) Trino plans for 6.4M keys are byte-identical. The change is inside the hash-table implementation. The [DuckDB plan](results/three-way/plans/duckdb-wide.txt) groups rows locally.

```text
Trino    Scan and project → partial aggregation → exchange
         → local hash partitioning → final aggregation → top ten
DuckDB   Parquet scan → projection → hash aggregation → top ten
```

The patch leaves scanning, aggregation state updates and exchange in place. Trino still spent about 5.4 times as long as DuckDB on the ungrouped SUM control, which bypasses the group hash table. That shows substantial differences outside the patched loop. The measurements cannot attribute a particular part of the gap to exchange, client costs or memory latency.

## Median CPU time per query

| Group count | Original Trino | Guarded Trino | DuckDB |
|---|---:|---:|---:|
| 3.2M | 2,242 ms | 2,277 ms | 596 ms |
| 6.4M | 2,564 ms | 2,503 ms | 670 ms |

CPU time sums work across cores and can exceed elapsed time. The short control queries are particularly sensitive to sampling and CPU accounting overhead. The [CSV](results/three-way/summary.csv) includes all readings.

## What the test measures

The driver starts a fresh process for each engine in each rotation. Only one engine runs at a time. All containers use the same local Docker VM on ARM64 with a quota of four CPUs and a 3 GiB memory limit. The data is uncompressed, plain-encoded Parquet on one Docker volume. Identical read-only mounts and the [input checksums](results/three-way/parquet.sha256) keep the files the same across engines. These are local results from December 15, 2026.

| Run | First | Second | Third |
|---|---|---|---|
| 1 | Original Trino | Guarded Trino | DuckDB |
| 2 | DuckDB | Original Trino | Guarded Trino |
| 3 | Guarded Trino | DuckDB | Original Trino |

Each process ran six warm-up rounds followed by eight measured rounds. Every round ran all four queries in shuffled order. The engines saw the same query sequence within each rotation. Each reported median therefore covers 24 observations in three processes. The results include 288 timed queries and 216 warm-ups.

- **Trino 484** ran as one coordinator and worker JVM with a Hive catalog and `task_concurrency=4`. Both builds recompiled the same upstream classes against the same distribution. The [guarded patch](patches/trino-484-guarded.patch) activates early reads at 2,097,152 slots per hash table. The three-way run used independent jars without the earlier timing switch.
- **DuckDB 2.0.1** ran as a persistent CLI with four threads, a 2 GB buffer-manager setting and views over the same Parquet files. Both engines use the same container memory ceiling. Their internal memory accounting differs.
- **Elapsed time** starts on the host before sending a statement to a running client. It ends when the host receives and decodes the result. Trino uses a persistent Python client and local HTTP. DuckDB uses a persistent CLI and CSV. Startup, result verification, CPU sampling and data generation are outside the timer. Client and query-planning costs matter most on short queries.
- **CPU time** is the change in the Linux engine container's `cpu.stat` usage counter around each query. It includes background activity and a small sampling cost. Trino's HTTP client runs separately. DuckDB's CLI runs inside its engine container. These are approximate whole-container times. No PMU cache or instruction counters were collected in this run.

## Input and correctness

The high-cardinality cases have 12,800,000 rows in one file, with four occurrences per key at 3.2M groups and two at 6.4M. The 100k case and the ungrouped control use 11,796,480 rows in 16 files. Compare engines **within a row**. The 100k and million-key layouts differ.

```sql
SELECT customer_id, sum(cents) AS revenue
FROM wide
GROUP BY customer_id
ORDER BY revenue DESC, customer_id
LIMIT 10;
```

Every measured execution and warm-up matched its saved answer. Ties in the top ten are broken by key. Separate validation queries removed the limit and returned the key, sum and count in key order. All three engines produced identical SHA-256 digests over the resulting integer CSV for 100,000, 3,200,000 and 6,400,000 rows. See the [full-result checks](results/three-way/groups.csv), [query texts and expected answers](results/three-way/queries.json) and [untimed plans](results/three-way/plans/).

## Reproduce

From the repository root, use `python3 check.py` to verify the saved results offline. Run `bash benchmark/three_way.sh` to rebuild both Trino variants, regenerate data, time all three engines, and check the complete results. See [setup and output paths](REPRODUCING.md).

[Three-way driver](benchmark/three_way.py) · [Statistics](benchmark/three_summary.py) · [All observations](results/three-way/) · [Earlier Trino-only patch experiment](REPORT.md)
