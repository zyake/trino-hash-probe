# Trino on random integer keys

**Packed keys plus direct INTEGER input to SUM cut median GROUP BY latency from 300.8 ms to 202.4 ms. DuckDB took 136.5 ms.** The prototype closed 59.9% of the observed latency gap and beat stock Trino in each of three runs. The dense array won one run against packed keys, but it requires a known range and tied stock Trino in the last run.

![Three process medians for each query. DuckDB was fastest. Packed Trino reduced grouped latency in every block.](docs/integer.svg)

| Engine | Grouped median | Time vs DuckDB | Reduction vs stock | Two sums |
|---|---:|---:|---:|---:|
| DuckDB 2.0.1 | 136.5 ms | 1.00× | 54.6% | 22.1 ms |
| Trino 484, packed keys + direct SUM | **202.4 ms** | **1.48×** | **32.7%** | 77.8 ms |
| Trino 484, dense index + direct SUM | 233.3 ms | 1.71× | 22.4% | 91.5 ms |
| Trino 484, unmodified | 300.8 ms | 2.20× | — | 103.8 ms |

These are **client times** on one local ARM64 machine. The [older Graviton measurements](COMPARISON.md) cover other builds. We have no instruction counts for the combined prototypes. The [earlier guarded patch](THREE_WAY.md) tested a separate optimization that reads upcoming hash buckets. This experiment leaves that patch out.

[Reproduce the tests](REPRODUCING.md#integer-experiments) · [Experimental patch](patches/trino-484-integer.patch) · [All timings and plans](results/combined/) · [Per-process statistics](results/combined/per-process.csv)

## What was randomized?

The SQL benchmark uses a reproducible dispersed layout. The [generator](benchmark/generate.sql) computes `customer_id = hash(i) % 100000` and derives cents from a different hash input. The order is irregular but the domain is dense. All engines read the same 11,796,480 rows in 16 uncompressed Parquet files with two plain INT32 columns. The 100,000 customer IDs cover 0 through 99,999. This workload favors direct indexing. Sparse IDs, skewed traffic and nullable columns may behave differently.

```sql
SELECT customer_id, sum(cents) AS revenue
FROM dispersed
GROUP BY customer_id
ORDER BY revenue DESC, customer_id
LIMIT 10
```

Within each round the [driver](benchmark/integer/combined/compare.py) shuffled this query, a grouped control with an explicit BIGINT cast and a two-sum control. The engines shared the same sequence in each block. Their process order rotated between blocks. The [lookup microbenchmark](#isolate-random-record-access) separately shuffled distinct keys and changed where their records lived.

## How repeatable was the improvement?

| Block, median client ms | DuckDB | Stock | Packed | Dense | Packed saving | Dense saving |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 145.0 | 303.7 | 202.4 | 275.5 | 33.3% | 9.3% |
| 2 | 136.5 | 300.8 | 216.2 | 197.3 | 28.1% | 34.4% |
| 3 | 96.3 | 232.7 | 179.8 | 233.3 | 22.7% | −0.3% |

Each block used four fresh processes, one active at a time. Each process ran 16 warm-ups and 20 measured executions of each query. The headline compares the medians of the three process medians. Calculating the reduction within each block first gives a median of **28.1% for packed and 9.3% for dense**. Both calculations use unrounded times. Closing 59.9% of the gap means saving 98.4 ms out of the original 164.3 ms difference from DuckDB.

Restricting the analysis to the final ten timed rounds kept the same grouped ranking. DuckDB took 145.9 ms, packed took 198.4 ms, dense took 217.5 ms and stock took 277.7 ms. Three process launches give limited precision, and other host load was uncontrolled. [Summary with final-ten measurements](results/combined/summary.csv)

## Why random lookups cost time

For a step-by-step example, the controlled locality test and the incremental effect of packing alone, see [the three root causes of expensive group lookup](ROOT_CAUSES.md).

A [diagnostic build](benchmark/integer/lookup/generate.py) counted calls separately from the timing tests. On the dispersed layout, 16 partial tables produced 1,599,025 intermediate rows for four final tables. Both stages looked up group IDs.

```text
11,796,480 input rows
    ↓ partial aggregation
 1,599,025 intermediate rows
    ↓ final aggregation
   100,000 groups → top 10
```

| One diagnostic query | Observation |
|---|---:|
| Total calls to find or insert a group | 13,395,505 |
| Existing groups found | 11,696,480 |
| Searches resolved in the first eight-slot window | 98.43% |
| Mean windows examined | 1.042 |
| Full key comparisons | 11,713,481 |
| Failed key comparisons | 17,001 (0.145%) |

Trino's [eight-byte control check](benchmark/original/FlatHash.java#L276-L316) handles most collisions in one read. A matching fingerprint still requires a full key check. The CPU uses the group ID to locate a record block, then reads the key within that block. Each step depends on information from an earlier read. [Trace totals](results/lookup/trace-summary.csv) · [Per-table histograms](results/lookup/trace-1.csv)

```text
Stock     fingerprint → candidate slot → group ID → record block → key → compare
Packed    fingerprint → candidate slot → [INTEGER key | group ID] → compare
Dense     bounded key → group ID array
```

In separate [Graviton4 profiles](results/lookup/profiles.csv), 14,377 of 28,441 JVM cycle samples fell inside the group-ID loop. Of those, 11,421 (79.4%) included candidate matching, including fingerprint tests that yielded no candidate. Batched hashing and resizing each took about 1.3% of all JVM cycle samples. Sample shares include generated code and callees. They cannot directly predict speedups.

### Isolate random record access

The [controlled lookup test](benchmark/integer/lookup/Locality.java) prefilled two stock tables. Every slot retained the same key and fingerprint in both. Only the group-ID numbering and corresponding record placement changed. For each row below both tables saw the identical input sequence, so the probes followed the same collision paths.

| Inputs | Records in key order | Records in shuffled order |
|---|---:|---:|
| 100k keys, sequential | **11.20 ns** | 12.98 ns |
| 100k keys, shuffled | 12.69 ns | **10.98 ns** |
| 800k keys, sequential | **17.48 ns** | 22.96 ns |
| 800k keys, shuffled | 21.70 ns | **16.78 ns** |

The winner reversed with the input order in all three JVMs. Aligning stored records with the shuffled probes reduced time per lookup by **13.5% at 100k and 22.7% at 800k**. The timed section used stock lookup code, existing groups only, and no aggregation. The experiment deliberately knows the future probe order. It isolates locality without assuming a production system can predict that order.

The seeded permutations used Java Random seeds 42, 43 and 44. Each JVM ran nine warm-ups and 14 measured randomized rounds per size. The four cases shown used 800,000 lookups per sweep. [Raw runs](results/lookup/locality.csv) · [Summary and slot-order controls](results/lookup/locality-summary.csv)

## Which change helped?

**Lookup alone.** An earlier test held the SUM cast in place. It rotated six variants in each of three modified JVMs. The table shows paired changes against the original algorithm inside the switchable JAR, with 16 measured rounds per JVM after 12 warm-ups. The baseline and measurement design differ from the comparison at the top.

| Lookup change | Median paired time saved | Faster rounds |
|---|---:|---:|
| Start at 131,072 slots | 0.9% | 26/48 |
| Start at 262,144 slots | −11.8% | 13/48 |
| Specialize INTEGER comparison and return the group ID directly | 5.8% | 29/48 |
| Specialize and pack the key and group ID together | 12.7% | 34/48 |
| Direct array with known bounds | 33.2% | 47/48 |

Packed beat the specialized comparison alone by 3.7% in the median pair, winning 30 of 48. The dense path had the strongest result here, but the advantage varied when we combined it with direct SUM and ran separate JVMs. **Do not add the isolated percentages.** [Distributions by JVM](results/lookup/timings.csv)

**SUM alone.** Stock Trino projects INTEGER inputs into temporary BIGINT blocks. The [overload](patches/trino-484-integer.patch) accepts INTEGER and reuses the existing long accumulation and combine functions. In a [separate within-JVM control](results/direct-sum/local.csv), direct input reduced the two-sum median from 169.4 to 89.5 ms versus explicit casts in the same modified JVMs. The grouped reduction was smaller at 15.9%, and reversed in one JVM.

**Controls in the combined test.** The query `SELECT sum(customer_id), sum(cents) FROM dispersed` bypasses the group table. Both prototypes use identical code for it. The difference between 77.8 and 91.5 ms therefore illustrates timing variability. In the grouped query, forcing `sum(CAST(cents AS bigint))` restored the projection. The original SQL saved 14.3% for packed and 7.6% for dense in the median within-round comparison. Even stock showed a 7.7% reversal despite equivalent cast plans, so small effects are uncertain. [Control SQL](results/combined/queries.json)

**Compiler controls.** On Graviton4, disabling HotSpot SuperWord increased grouped latency by 3.5% and disabling Clang loop and SLP vectorization increased it by 3.2% on matched DuckDB builds. These switches leave explicit SIMD and engine-level batch processing in place. [Per-process evidence](results/vectorization/per_process.csv) · [Paired effects](results/vectorization/changes.csv) · [JIT investigation](JIT.md)

## What to test next

Start with the packed implementation for general non-null INTEGER inputs and measure the cost of its extra array. The prototype keeps the original records for output and adds 1 MiB per 131,072-slot table. A production implementation could replace the existing group-ID array. Test sparse IDs, nullable keys, skew and larger tables before selecting it. Reserve direct indexing for ranges that fit a memory budget, with fallback for unseen keys.

**The patch is a benchmark prototype.** It assumes plain non-null INTEGER group keys and the dense variant hardcodes the range. Copying, nulls, fallback, memory accounting during growth and regression testing need work before deployment.

## Reproduction and scope

All 720 measured queries and 576 warm-ups matched their expected answers. All 12 ordered result checks matched the DuckDB reference across 100,000 triples of customer ID, revenue and count. All 36 plans were checked. Trino retained 1,599,025 partial rows for grouping and reported no spills. [Plan and digest example](results/combined/1-packed.check)

Each database ran alone in an ARM64 Docker container on a Mac with a four-CPU quota and 3 GiB cap. Trino used one coordinator and worker JVM with task concurrency four, Corretto 25.0.5.1 and Hive over local Parquet. DuckDB used four threads and a 2 GB database memory setting. The common host clock includes query planning, client transport and decoding. Trino used loopback HTTP and DuckDB used a persistent CLI over pipes. Startup, file generation, analysis, warm-ups and plan capture are excluded. These end-to-end times do not isolate operator CPU cost or predict distributed performance.

[Replay instructions](REPRODUCING.md#integer-experiments) · [Evidence guide](results/combined/README.md) · [Offline checks](benchmark/integer/check.py)
