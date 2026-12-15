# When early bucket reads help Trino 484

This report covers the original patch experiment. See the [DuckDB comparison and instruction profiles](COMPARISON.md) for the wider investigation. For elapsed times against DuckDB, see the [three-way comparison](THREE_WAY.md) from December 15.

**The size of each active hash table predicted whether early reads would help.** A query with millions of distinct keys can still build several small tables. With 100,000 keys the extra pass slowed the lookup loop. With 3.2 million keys in one table the full grouped query took about 16% less time.

Local measurements, December 13, 2026. Linux ARM64 Docker containers on a Mac, Trino 484, Corretto 25.0.5.1, one coordinator/worker JVM, a quota of four CPUs, 3 GiB, Hive reading local uncompressed Parquet. This experiment measures elapsed time and Trino's CPU time. It did not measure hardware cache misses, memory latency, or a DuckDB performance baseline.

## Full-query results

The [guarded patch](patches/trino-484-guarded.patch) enables the extra pass at **2,097,152 slots per table**. The threshold comes from the local lookup measurements below. The SQL tests used separate datasets. The generators for the two 12.8-million-row datasets hold row count, amounts, sort order, column types and file layout constant while changing the group key. Each key appears four times in one dataset and twice in the other.

| Distinct keys | Task concurrency | Off median | On median | Paired latency change | Paired CPU change | Faster pairs |
|---:|---:|---:|---:|---:|---:|---:|
| 3,200,000 | 1 | 1,003.8 ms | 836.7 ms | −15.96% | −14.84% | 24/24 |
| 3,200,000 | 4 (default) | 593.7 ms | 601.9 ms | −3.46% | −0.66% | 13/24 |
| 6,400,000 | 4 (default) | 688.4 ms | 651.1 ms | −6.19% | −8.45% | 16/24 |

Each row combines 24 randomized pairs, 12 in each of two fresh JVMs. Negative changes mean less time. The latency columns are the two marginal medians. The percentage is the median of individual paired changes, computed as 100 × (on / off − 1). These statistics can differ in magnitude or sign when measurements vary. The [full summary](results/large.csv) contains both, interquartile ranges, and each JVM separately.

With 3.2 million keys and concurrency one, the time reduction appeared in both JVMs. The middle half of paired latency changes fell between −19.4% and −12.3%. At concurrency four the extra pass did no work in the diagnostic run, and the middle half ranged from −8.3% to +10.2%. The default-concurrency baseline was faster than the optimized single-concurrency query. **Keep the parallelism when evaluating the optimization.**

At 6.4 million groups and the default concurrency of four, the extra pass covered 62.5% of the final probes. Latency improved in 10 of 12 pairs in the first JVM and 6 of 12 in the second. Median paired latency changes were −9.4% and −1.8%, respectively. The pooled middle half ranged from −11.5% to +5.0%. CPU time decreased in 19 of 24 pairs. This is promising evidence of CPU savings with a less consistent effect on wall time.

### What the tables actually saw

In a separate build, counters recorded the final capacity and the number of rows entering the early-read loop. These counters were absent during timing. The final operators in [the single-concurrency plan](results/runs/large-1-plan.txt) and [the default plan](results/runs/default-1-plan.txt) received the same number of rows overall. The following counts exclude partial aggregation tables.

| Groups · concurrency | Final tables | Slots per final table | Final probes with early reads | Coverage |
|---|---:|---:|---:|---:|
| 100k · 4 | 4 | 32,768 | 0 of 1,599,025 | 0.0% |
| 3.2M · 1 | 1 | 4,194,304 | 11,589,770 of 12,612,117 | 91.9% |
| 3.2M · 4 | 4 | 1,048,576 | 0 of 12,612,117 | 0.0% |
| 6.4M · 4 | 4 | 2,097,152 | 7,950,405 of 12,714,708 | 62.5% |

[Capacity log for 100k and 3.2M](results/runs/capacity.csv) · [Capacity log for 6.4M](results/runs/wide-capacity.csv) · [6.4M execution plan](results/runs/wide-1-plan.txt)

The prepass does not change the number of groups emitted. At 3.2 million keys Trino reported 102,455,662 physical input bytes and 151,364,498 internal exchange input bytes in both modes. The client checked every timed top-ten answer against a fixed reference, checked the input-row count and rejected reported spills.

```sql
SELECT customer_id, sum(cents) AS revenue
FROM many
GROUP BY customer_id
ORDER BY revenue DESC, customer_id
LIMIT 10
```

## Where the code changes

```text
FlatGroupByHash   reserve room → hash up to 1,024 rows
                                     │
                    table has ≥ 2,097,152 slots?
                        │ yes                  │ no
                        ▼                      │
                 read first-bucket metadata    │
                 for all rows in this batch    │
                        │                      │
                        ▼                      ▼
FlatHash          putIfAbsent in original input order
                    → check eight control bytes at once
                    → follow candidate group IDs and compare keys
                    → return a matching ID or insert a group
```

[DuckDB's grouped hash table](https://github.com/duckdb/duckdb/blob/v2.0.1/src/execution/aggregate_hashtable.cpp#L895-L941) reads entry occupancy while preparing offsets and salts and uses the count in a consistency check. [Trino batches hashes](https://github.com/trinodb/trino/blob/484/core/trino-main/src/main/java/io/trino/operator/FlatGroupByHash.java#L526-L538) and [compares eight tags at once](https://github.com/trinodb/trino/blob/484/core/trino-main/src/main/java/io/trino/operator/FlatHash.java#L276-L315). These techniques are compatible. One targets overlap across rows and the other checks nearby slots for a single row.

The adaptation issues ordinary Java loads from Trino's separate `control` and `groupIdsByHash` arrays. Occupied slots have a negative signed control byte and a nonnegative group ID. Empty slots have a zero control byte and an ID of −1. The loop accumulates disagreement between the two occupancy bits, followed by one check after the batch. That check makes the reads observable to the JVM. There is no data-dependent Java branch inside the per-row prepass. The source patches add no scratch arrays, native calls or changes to the existing probe sequence.

Pre-read results never decide whether a row matches. An earlier row in the batch can insert a key that a later row needs. Repeating the original probe preserves that dependency. The change applies to ordinary `addPage` and `getGroupIds` paths. Specialized dictionary and run-length paths are unchanged. [Single BIGINT keys](https://github.com/trinodb/trino/blob/484/core/trino-main/src/main/java/io/trino/operator/GroupByHash.java#L82-L100) use a different implementation.

## How the cutoff was selected

The [always-on version](patches/trino-484-prefetch.patch) was compared with the original in the same JVM on prefilled tables. Each sample calls Trino's `getGroupIds` on 1,048,576 existing INTEGER keys in 8,192-row pages. The benchmark includes hashing, normal probing, key comparison and group-ID output. It excludes Parquet scanning, inserting new groups, updating SUM, and exchange. Two JVMs ran sizes in opposite orders with different seeds. Each size had 12 warm-up pairs and 24 measured pairs per JVM. Order within a pair was randomized and balanced. Load factor was about 76.3% at every size.

| Groups | Slot metadata | Original ns/row | Early reads ns/row | Paired change | Faster pairs |
|---:|---:|---:|---:|---:|---:|
| 100,000 | 640 KiB | 7.22 | 7.79 | +8.58% | 1/48 |
| 200,000 | 1.25 MiB | 9.05 | 9.19 | +4.54% | 10/48 |
| 400,000 | 2.5 MiB | 10.28 | 10.66 | +1.78% | 17/48 |
| 800,000 | 5 MiB | 12.73 | 12.32 | −5.30% | 31/48 |
| 1,600,000 | 10 MiB | 23.12 | 17.12 | −26.36% | 42/48 |
| 3,200,000 | 20 MiB | 47.34 | 30.47 | −36.50% | 48/48 |
| 6,400,000 | 40 MiB | 68.39 | 41.30 | −39.10% | 48/48 |

Metadata is calculated as five bytes per slot, excluding array headers, padding, key records and all aggregate state. At the cutoff, the two main arrays occupy about 10 MiB. The initial [independent lookup run](results/runs/lookups.csv) also saw overhead at 100,000 groups, +10.3% for random keys and +12.1% for keys sorted within each page. At 800,000 groups the initial change was only −0.9%, which cautions against choosing an aggressive cutoff. The [scale sweep](results/runs/scale.csv) shows consistent benefits at larger sizes.

A plausible interpretation is that the CPU overlaps independent loads when the table is large. Small tables give the extra loop less latency to hide, and reading the first slot can be wasted when another slot holds the match. This remains a hypothesis about the mechanism. Compiler records show that HotSpot compiled the method, including level 4 in the [unconditional build](results/runs/2-jit.txt). The benchmark does not establish which instructions were emitted or how many cache misses were hidden.

## The earlier 100,000-key workload

The original 11,796,480-row dataset has 16 files and 96 row groups. The second layout sorts by key inside each row group. The [data checks](results/runs/checks.txt) compare the multisets. Unconditional early reads were tested on both, alongside an ungrouped two-SUM control that never uses this hash table.

| Same-JVM workload | Paired latency change | Paired CPU change | Faster pairs |
|---|---:|---:|---:|
| Dispersed keys | −2.8% | +1.5% | 29/48 |
| Key order within row group | +0.6% | +1.2% | 23/48 |
| Ungrouped SUM control | +9.0% | −1.3% | 19/48 |

The control also varied materially in the four initial [independent JVM runs](results/summary.csv). Its median latency moved by −15.0%, while dispersed grouping appeared to improve by 7.3%. This is why the paired trials and the isolated size sweep matter. The evidence does not support an end-to-end speedup for the original workload.

## Validation and limits

- Both patches passed `git apply --check`. Applying them to the verified 484 sources reproduced the Java files used for testing. Two Java classes and their nested classes were rebuilt against the 484 distribution. The full Trino Maven suite was not run.
- [Java tests](results/tests.log) checked 26,969,408 group IDs per build on the original, always-on and guarded variants. Coverage includes collisions, duplicates, NULLs, signed extremes, slices, two columns, dictionary and run-length blocks, copies, simulated memory denials, both ingestion paths, batch boundaries and growth through the cutoff.
- Eight ordered 100,000-group SQL result digests matched across two layouts and four separate JVMs. The uninstrumented original and guarded builds each matched DuckDB for all 3.2 million and 6.4 million ordered rows of (key, sum, count), verified by SHA-256 over canonical CSV. See [3.2M validation](results/diagnostic.log) and [6.4M validation](results/wide-diagnostic.log).
- Paired SQL runs use a benchmark-only switch. All grouped queries produced the expected mode tokens in the server logs. The two paths share the same JVM and switch overhead. The build used for the capacity trace was separate. See [reproduction instructions](REPRODUCING.md) and [raw data](results/runs/).
- Results are from one host and synthetic INTEGER keys. Input distribution, per-table load, parallelism, JVM, hardware and memory bandwidth may shift the crossover. The paired results are descriptive. Trials in a JVM are not independent machines. Recheck on target hardware, including hardware counters and concurrent workloads, before considering a production change.
