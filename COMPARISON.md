# DuckDB vs Trino — why does Trino execute more instructions per row?

**On the same two Graviton4 cores, Trino 484 retired 5.54× as many instructions per input row as DuckDB 2.0.1 for a 100,000-group aggregation.** The largest measured Trino costs were assigning group IDs and preparing values for aggregation. A separate two-column `SUM` test isolated one concrete improvement. Moving integer widening into the Parquet reader reduced Trino's instruction count by **64.1%**.

| Graviton4 · 100,000 groups | Trino | DuckDB | Trino / DuckDB |
|---|---:|---:|---:|
| Instructions per input row | 527.38 | 95.23 | **5.54×** |
| Cycles per input row | 196.08 | 56.36 | 3.48× |
| L1 data refills per input row | 7.08 | 6.12 | 1.16× |
| L2 data refills per input row | 2.33 | 2.09 | 1.12× |
| Median latency | 459.6 ms | 135.3 ms | **3.40×** |

The instruction gap was **432.15 instructions per row**, about 5.10 billion instructions over 11,796,480 rows. These are retired CPU instructions across the engine, including background work. The denominator is the number of source rows. Work on intermediate rows also counts.

[Hardware measurements](results/graviton/engines.csv) · [Methodology and raw data](results/graviton/README.md) · [Three-way timings and plans](THREE_WAY.md)

## 1. What work does each engine do?

Both engines process batches. A [Trino driver](https://github.com/trinodb/trino/blob/484/core/trino-main/src/main/java/io/trino/operator/Driver.java#L372-L417) moves a page when its downstream operator is ready. A [DuckDB pipeline executor](https://github.com/duckdb/duckdb/blob/v2.0.1/src/parallel/pipeline_executor.cpp#L375-L418) fetches a chunk and pushes it through the current pipeline. The difference becomes clearer in the work each engine does on that batch.

```sql
SELECT customer_id, sum(cents) AS revenue
FROM dispersed
GROUP BY customer_id
ORDER BY revenue DESC, customer_id
LIMIT 10;
```

```text
Trino 484                                 DuckDB 2.0.1
Read two INT32 columns                    Read two INT32 columns
          ↓                                         ↓
Build a BIGINT block for cents            Project customer_id and cents
          ↓                                         ↓
Partial hash aggregation                  Hash aggregation
          ↓                               with INTEGER input to SUM
Exchange and partition by key                       ↓
          ↓                                         │
Final hash aggregation                              │
          ↓                                         ↓
Top ten                                   Top ten
```

The [Trino plan](results/graviton/plans/paired-group.txt) produced **1,599,025 partial rows** before combining them into 100,000 final groups. The corresponding [DuckDB plan](results/three-way/plans/duckdb-dispersed.txt) shows one hash aggregation operator, which can still merge thread-local state internally. The plan diagram omits intermediate operators. The two plans come from separate runs of the same query shape.

## 2. Why is even a simple SUM expensive?

With grouping removed, the Graviton4 comparison still measured **170.72 versus 36.70 instructions per row** for `SELECT sum(customer_id), sum(cents) FROM dispersed`. Both engines read the same columns.

| Step | Trino with INTEGER inputs | DuckDB with INTEGER inputs |
|---|---|---|
| Read | Decode INT32 into integer blocks | Decode INT32 into vectors |
| Prepare for SUM | Project each column into a separate BIGINT block | The aggregate accepts 32-bit integer input |
| Accumulate | Read the BIGINT values into SUM | Widen within the aggregate as needed |

Trino's [cast function](https://github.com/trinodb/trino/blob/484/core/trino-main/src/main/java/io/trino/type/IntegerOperators.java#L134-L139) is trivial. Its [projection loop](https://github.com/trinodb/trino/blob/484/core/trino-main/src/main/java/io/trino/sql/gen/PageFunctionCompiler.java#L335-L427) does the repeated work of obtaining values, handling nulls and [writing new blocks](https://github.com/trinodb/trino/blob/484/core/trino-spi/src/main/java/io/trino/spi/block/LongArrayBlockBuilder.java#L62-L78). Two 8-byte outputs per row amount to **180 MiB** of logical values across this scan. This calculation excludes metadata and says nothing about peak memory or DRAM traffic.

DuckDB provides [an INTEGER-input SUM](https://github.com/duckdb/duckdb/blob/v2.0.1/extension/core_functions/aggregate/distributive/sum.cpp#L405-L434) and [a statistics-based alternative](https://github.com/duckdb/duckdb/blob/v2.0.1/extension/core_functions/aggregate/distributive/sum.cpp#L288-L303). Both accept `int32_t`. The results agreed on these inputs. Return types and overflow behavior can differ on other data.

### A controlled change in Trino

A second Graviton4 run used different table declarations over the **same files**. Declaring the SUM inputs as BIGINT let the [reader widen values in batches](https://github.com/trinodb/trino/blob/484/lib/trino-parquet/src/main/java/io/trino/parquet/reader/decoders/ValueDecoders.java#L1143-L1163). The grouped query retained its INTEGER key to keep the hash implementation fixed.

| Trino-only experiment | Original instructions/row | Reader widening | Change | Median latency | Pairs with fewer instructions |
|---|---:|---:|---:|---:|---:|
| Two SUMs | 212.90 | 76.42 | **−64.1%** | 181.7 → 113.5 ms | 20/20 |
| Grouped revenue | 531.17 | 478.43 | **−9.9%** | 486.1 → 457.9 ms | 16/20 |

Compare the [original SUM plan](results/graviton/plans/paired-sum.txt) with the [reader plan](results/graviton/plans/paired-sum_decode.txt). Trino reported 95,162,688 physical input bytes for both. The reader plan avoids a separate projection. Changing the declared type can also affect batch sizing. The measured reduction belongs to the whole path change. Baseline counts vary across JVMs, so compare the two paths within this experiment. [Control data](results/graviton/controls.csv)

## 3. What dominates GROUP BY?

The Trino profiles below assign each sampled instruction stack to a single category. Reading down a column avoids counting a parent method and its child twice.

| Share of Trino instruction samples | Two SUMs | GROUP BY |
|---|---:|---:|
| Assign group IDs, including hash lookup and comparison | — | **48.4%** |
| Project input values | **72.2%** | 13.6% |
| Produce grouped output | — | 10.8% |
| Run the aggregate loop | 6.7% | 8.1% |
| JVM compiler threads | 9.4% | 8.1% |
| Parquet primitive reader | 1.8% | 0.7% |
| Other sampled work | 10.0% | 10.1% |

Within group-ID assignment, **17.3% of all grouped samples** went to key equality and another **19.2%** to the rest of candidate matching. Creating a new group accounted for 1.8%. Trino [checks eight control bytes together](https://github.com/trinodb/trino/blob/484/core/trino-main/src/main/java/io/trino/operator/FlatHash.java#L276-L315), then follows a candidate group ID to compare the stored key. These repeated lookups are a stronger optimization target than insertion alone.

Percentages may not sum to 100% due to rounding. The two profiles contain 23,775 and 25,715 retired-instruction samples. Only Trino was sampled at method level. **48.4% is a share of Trino's samples.** It cannot be assigned directly to the difference between engines. [Counts by pass](results/graviton/profile.csv) · [Classification rules](docs/instructions.py)

## 4. Can better cache locality close the gap?

Sorting keys within each original Parquet row group preserved the input records, file membership and Trino exchange volume. It reduced Trino's L2 refills per row by **48.5%** and latency by **24.8%**, while instructions per row fell only **4.0%**. Locality clearly mattered. It left most of the instruction gap intact. The cost of sorting is excluded.

A separate four-CPU ARM64 experiment tested a [DuckDB-inspired patch](patches/trino-484-guarded.patch) that reads starting buckets early on large hash tables. The chart uses local Docker timings. The earlier Graviton4 measurements used two cores.

![Local comparison of original Trino, guarded Trino and DuckDB. At 6.4 million groups median latency was 678.2 ms, 654.9 ms and 175.8 ms respectively.](docs/three-way.svg)

At 6.4 million groups the patch saved 23.3 ms, closing **4.6%** of the original elapsed-time gap. At 100,000 groups the guarded build was **11.6% slower** despite the extra pass being skipped in the earlier capacity trace. The cause of that regression remains uncertain. The patch experiment did not collect hardware counters.

## 5. Would more aggressive JIT compilation help?

A [separate HotSpot experiment](JIT.md) used stock Trino 484 on local ARM64 Docker. With the compiler limited to C1, elapsed time after warm-up was **3.89×** the default for two sums and **2.52×** for 100,000 groups. Forcing four hash lookup methods inline changed the grouped median from 296.5 to 289 ms, with mixed results across JVMs. This experiment measured time only. It cannot establish how many of the extra instructions on Graviton4 came from missed inlining.

## 6. What to test next

1. **For SUM**, prototype direct INTEGER input to Trino's aggregate loop. Keep checked accumulation, null handling and mask semantics. Compare against both the original projection and the existing reader-widening control.
2. **For GROUP BY**, isolate key comparison and group-ID retrieval. Hold the key type, row order and exchange volume constant while changing the lookup representation.
3. **For the remaining gap**, profile DuckDB at method level and repeat the hardware comparison on the same host. The current evidence cannot partition the entire instruction difference between the two engines.

These results describe single-node, local Parquet queries with one active query at a time. They do not measure distributed throughput, remote storage or federated joins. Run `python3 check.py` for the offline evidence checks and see [reproduction instructions](REPRODUCING.md) for fresh local SQL runs.
