# Why GROUP BY lookups cost so much in Trino 484

**Finding a candidate is usually quick. Verifying that it belongs to the right customer is where the work concentrates.** In a local trace, 99.44% of successful lookups finished in the first eight slots. In separate Graviton4 profiles, candidate matching accounted for 79.4% of the cycles sampled inside the group-ID loop. The strongest controlled evidence points to how the CPU reaches the stored key and how recently it used nearby records.

| Root cause | Question it answers | Evidence |
|---|---|---|
| [#1 · Dependent memory accesses](#1-dependent-memory-accesses) | Why can a first-window hit still be expensive? | The slot yields a group ID, which identifies a record block and the stored key. The code establishes that dependency. |
| [#2 · Poor cache locality](#2-poor-cache-locality) | Why does input order change speed? | Keeping every key in its hash slot while aligning record order with shuffled probes cut lookup time by **13.5% at 100k keys** and **22.7% at 800k**. |
| [#3 · Generic key representation](#3-generic-key-representation) | Which work can a single INTEGER key avoid? | A specialized comparison loop saved **5.8%** in median paired query time. Specialization plus packing saved **12.7%** against the same baseline. |

The three causes interact. The representation determines which addresses the CPU needs. Dependencies determine when it can start each read. Locality affects how long it waits. Adding these percentages would count some of the same work more than once.

**Does the JVM scatter every field across the heap?** No. We measured two adjacent integer fields in HotSpot. Trino's extra reads come from storing the group ID and key in separate arrays. [Compare the three memory layouts](#where-the-key-lives-in-trino-and-duckdb) to see which reads the packed Java prototype removes.

## Workload and scope

```sql
SELECT customer_id, sum(cents) AS revenue
FROM dispersed
GROUP BY customer_id
ORDER BY revenue DESC, customer_id
LIMIT 10
```

The [generator](benchmark/generate.sql) distributes 100,000 customer IDs across 11,796,480 rows using `hash(i) % 100000`. The key sequence looks random, but its range is compact. Each input contains the same two non-null INTEGER columns in 16 uncompressed Parquet files. This distinction matters for direct indexing.

The local trace observed 16 partial tables processing the source rows and four final tables processing 1,599,025 partial sums. That makes **13,395,505 lookups** before the final 100,000 groups reach the top-ten step. The sampled CPU profiles came from a different, two-core Graviton4 system. The [head-to-head report](OPTIMIZATION.md) compares the complete query against DuckDB.

## 1. Dependent memory accesses

![An illustrative lookup follows a matching slot to group ID 2051, record block 2, and the record at offset 15.](docs/lookup-chain.svg)

### What the CPU needs before it can read the key

[FlatGroupByHash](benchmark/original/FlatGroupByHash.java#L503-L548) computes hashes for up to 1,024 positions at a time. [FlatHash.getIndex](benchmark/original/FlatHash.java#L276-L316) uses seven bits as a fingerprint and the following bits to choose a starting slot. A 64-bit load checks eight control bytes together. Two different keys can share a fingerprint, so a candidate still needs an equality check.

In the illustration, a row for customer 42 produces candidate slot `s`. The ID and slot are illustrative. The block size and five-byte record width come from [the code](benchmark/original/FlatHash.java#L51-L67) and [the measured tables](results/lookup/trace-1.csv).

| Step | Operation | What becomes available |
|---|---|---|
| 1 | Read `groupIdsByHash[s]` | Group ID 2,051 |
| 2 | Compute `2051 >> 10` and `(2051 & 1023) × 5` | Block index 2 and byte offset 15 |
| 3 | Read `fixedSizeRecords[2]` | Reference to the block containing the key |
| 4 | Read the record at offset 15 and compare its key with 42 | Confirmation that the input belongs to group 2,051 |

The CPU can compute the offset and block index together once it has the group ID. It still needs the block reference to address the stored value. A delay fetching the ID can therefore delay the record read too. Independent rows may overlap. These are logical dependencies, not four measured cache misses. [Record addressing and equality](benchmark/original/FlatHash.java#L449-L489)

### Why collisions are a weaker explanation here

| Untimed trace, dispersed input | Count | Interpretation |
|---|---:|---|
| All searches ending in the first eight slots | 13,185,693 / 13,395,505 | 98.43% including insertions |
| Existing groups found in the first eight slots | 11,631,359 / 11,696,480 | 99.44% of hits |
| Failed full-key checks | 17,001 / 11,713,481 | 0.145% of candidate comparisons |
| Searches needing ten or more windows | 2,930 / 13,395,505 | 0.022% of all searches |

The first slot and the first eight-slot window differ. Only 76.68% finished at the home slot. Most displacement was handled within one window. Failed candidate checks include false fingerprint matches and do not count full-hash collisions. The long tail still matters at high occupancy. Calls made at 80% occupancy or higher comprised 3.2% of all calls but accounted for 57.3% of the extra windows. [Trace summary, token 100](results/lookup/trace-summary.csv) · [Instrumentation](benchmark/integer/lookup/generate.py)

### Where the cycle samples landed

In the [Graviton4 profiles](results/lookup/profiles.csv), 14,377 of 28,441 JVM cycle samples fell inside the group-ID loop. Within those 14,377 samples, 11,421 included candidate matching. That is **79.4% of the loop and 40.2% of all JVM cycle samples**. The candidate path also includes fingerprint tests that yielded no candidate. The share is an indication of where to investigate, not a prediction of the speedup from removing one read.

| Path | Share of JVM instruction samples | Share of JVM cycle samples |
|---|---:|---:|
| Candidate matching, including equality | 36.48% | 40.16% |
| Other index search | 4.29% | 4.00% |
| Batched hash calculation | 1.96% | 1.28% |
| Resizing | 1.91% | 1.21% |
| Inserting new records | 1.78% | 1.52% |
| Other work inside the group-ID loop | 2.01% | 2.40% |
| **Whole group-ID loop** | **48.43%** | **50.55%** |

The nested `valueIdentical` path alone appeared in 21.04% of all cycle samples. It is already counted within candidate matching. No measurement here assigns a precise stall time to a particular load.

## 2. Poor cache locality

**The same lookup algorithm got faster when the next request accessed a nearby record.** We tested this separately from the question of how many hash slots the search needed.

![The winning record layout reverses with probe order. For 800k shuffled keys, aligned records took 16.78 ns compared with 21.70 ns for records in key order.](docs/lookup-locality.svg)

### Controlled test with the collision paths held fixed

The [locality benchmark](benchmark/integer/lookup/Locality.java#L43-L101) built two prefilled tables with the same keys and control bytes. In the second table it assigned new group IDs and moved the records accordingly. For each input sequence, both tables therefore visited the same hash slots and verified the same keys. The difference was the sequence of record addresses reached through those IDs.

When the probe order changed from sequential to shuffled, the winning layout switched in all three JVMs at both sizes. As a control, visiting the 100k table in physical slot order gave **9.96 versus 9.91 ns** per lookup. Neither record layout matched that sequence. This reversal makes a stronger case for locality than a single sorted-versus-unsorted SQL run.

The timed section performed existing-key lookups and wrote IDs to a result array. It excluded table creation, record rearrangement, aggregation and exchange. The test deliberately knew the future probe order. A production system would have to obtain that locality cheaply enough to justify the effort. [Raw sweeps](results/lookup/locality.csv) · [Medians by JVM](results/lookup/locality-summary.csv)

### Cross-check with real queries on Graviton4

The second layout sorts by customer within each 122,880-row Parquet row group. Both layouts contained identical rows, and Trino reported 19,189,533 exchange bytes in each. In the separate local trace both generated exactly 1,599,025 partial sums and required almost identical numbers of search windows per call.

| Whole-engine metric | Dispersed | Ordered within row group | Change |
|---|---:|---:|---:|
| Retired instructions per row | 527.38 | 506.57 | −3.9% |
| Cycles per row | 196.08 | 143.81 | −26.7% |
| L2 data refills per row | 2.33 | 1.20 | −48.5% |
| Backend stall cycles per row | 95.74 | 45.93 | −52.0% |
| Branch mispredictions per 1,000 rows | 524 | 669 | +27.7% |
| Median client latency | 459.6 ms | 345.7 ms | −24.8% |

The CPU retired nearly as many instructions but spent fewer cycles doing it. Branch mispredictions rose as elapsed time fell. The combination supports locality as a major contributor here. Sorting also changes aggregate-state reuse and insertion order, so the entire 24.8% cannot be assigned to the key record. L2 refills can be serviced by another cache. They do not establish DRAM latency.

[Engine medians](results/graviton/engines.csv) · [Raw events including stalls and branches](results/graviton/trino.jsonl) · [Data layout generator](benchmark/layouts.py) · [Counter methodology](results/graviton/README.md)

## 3. Generic key representation

**The common INTEGER case uses machinery that can also handle composite and variable-width keys.** The stored records in this trace used one marker byte and a four-byte key. No hash was cached in the record. The generic [comparison path](benchmark/original/FlatHash.java#L464-L489) still resolves a record location and invokes a generated equality strategy. The JVM can inline or simplify parts of this code, so source-level call counts alone cannot establish overhead.

![Paired full-query savings with a fixed SUM path. Specialized comparison saved 5.8%, packed records 12.7%, and bounded direct indexing 33.2%.](docs/lookup-variants.svg)

### Where the key lives in Trino and DuckDB

For a successful lookup of customer 42, follow the data needed to verify the candidate. The key and group ID below are illustrative. Each arrow indicates a dependency, and a read may hit in cache.

```text
Trino 484      [fingerprint] → [group ID 2051] → [block reference] → [key 42]
DuckDB 2.0.1   [salt | row pointer] → [row containing key 42]
Packed Trino   [fingerprint] → [key 42 | group ID 2051]
```

| Implementation | What the CPU can do after a fingerprint match |
|---|---|
| [Trino 484](benchmark/original/FlatHash.java#L449-L489) | Use the group ID to select a block and locate the five-byte record inside it. |
| [DuckDB 2.0.1](https://github.com/duckdb/duckdb/blob/v2.0.1/src/execution/aggregate_hashtable.cpp#L975-L986) | Follow the row pointer to compare the key. The [default 64-bit entry](https://github.com/duckdb/duckdb/blob/v2.0.1/src/include/duckdb/execution/ht_entry.hpp#L20-L51) combines a 16-bit hash fingerprint (salt) with a 48-bit pointer. |
| [Packed Trino](patches/trino-484-integer.patch#L143-L161) | Load one Java `long`, compare the upper 32 bits with the input key and return the lower 32 bits as the group ID on a match. |

The diagram ends at key verification. It omits batching, retries and access to the SUM state. Counting arrows cannot predict the latency of a complete query.

### What the JVM actually stores

We inspected a small Java class with two `int` fields in the [pinned Trino 484 image](benchmark/config.sh) on ARM64 using Corretto 25.0.5.1. HotSpot placed `key` at byte offset **12** and `groupId` at **16** within the same object. The difference between an array of references and an array of values matters here.

| Container | Storage for consecutive elements | Evidence |
|---|---|---|
| C++ `std::vector<Entry>` with two 32-bit fields | Entries sit side by side, typically 8 bytes each | Illustrative C++ layout, distinct from DuckDB's actual entry above |
| Java `Entry[]` | References sit 4 bytes apart. Each refers to a separate object when populated with distinct entries. | Measured reference stride |
| Java `byte[][]` | Block references sit 4 bytes apart. Bytes inside each block sit 1 byte apart. | Measured both strides |
| Java `long[]` | Packed key and ID pairs sit 8 bytes apart. | Measured value stride |

[Trino's `FlatHash`](benchmark/original/FlatHash.java#L73-L75) already uses primitive arrays. For roughly 100,000 groups, it stores keys in **98 byte arrays** of 1,024 records each. Groups in one block share a single array header. The cost arises when the CPU must read an ID and a block reference before it can address a key. Packing shortens this path while keeping the data on the Java heap.

<details>
<summary>Reproduce the field offsets and array strides</summary>

Run from the repository root. This diagnostic uses HotSpot's internal layout API in a separate JVM. Offsets and reference widths can change with JVM settings. The [JVM specification](https://docs.oracle.com/javase/specs/jvms/se25/html/jvms-2.html#jvms-2.7) leaves object representation to the implementation.

```bash
source benchmark/config.sh
docker run --rm -i --network none --cpus 1 --memory 512m --entrypoint bash "$TRINO" -ec '
  cd /tmp
  cat > Layout.java
  java -version
  javac Layout.java
  java --sun-misc-unsafe-memory-access=allow Layout
' <<'JAVA'
import sun.misc.Unsafe;

class Layout {
    static final class Entry { int key; int groupId; }
    public static void main(String[] args) throws Exception {
        var field = Unsafe.class.getDeclaredField("theUnsafe");
        field.setAccessible(true);
        var api = (Unsafe) field.get(null);
        for (var name : new String[]{"key", "groupId"}) {
            System.out.println(name + " offset " + api.objectFieldOffset(Entry.class.getDeclaredField(name)));
        }
        for (var type : new Class<?>[]{Entry[].class, int[].class, long[].class, byte[].class, byte[][].class}) {
            System.out.println(type.getSimpleName() + " stride " + api.arrayIndexScale(type));
        }
    }
}
JAVA
```

</details>

### The cost of a separate key store

At the end of a typical partial aggregation, around 99,940 distinct groups occupied a table with 131,072 slots. Its main array payloads were approximately 128 KiB for control bytes, 512 KiB for group IDs and 490 KiB for 98 blocks of 1,024 five-byte records. That totals **1.10 MiB per partial table** before headers, block references, aggregate state and temporary storage. This estimate applies to a single table and does not imply all 16 tables were simultaneously resident.

The [packed prototype](patches/trino-484-integer.patch#L143-L177) stores a second copy of each key beside its group ID. One 64-bit read retrieves both after a fingerprint match. It still compares the entire key, and it keeps the original records for output. The added array costs **1 MiB per 131,072-slot table**. A design that replaces the original group-ID array could reduce that overhead.

### Which intervention paid off?

The lookup-only study randomized six variants within each modified JVM, keeping the SUM projection in place. The reference used the original lookup algorithm inside the same benchmark binary. Positive values mean less client time. The middle half describes trial variability.

| Comparison | Median paired saving | Middle half of savings | Faster rounds |
|---|---:|---:|---:|
| Start at 131,072 slots vs reference | 0.9% | −20.5% to 21.8% | 26/48 |
| Start at 262,144 slots vs reference | −11.8% | −28.5% to 0.4% | 13/48 |
| Specialized INTEGER loop vs reference | 5.8% | −6.1% to 17.5% | 29/48 |
| Specialized loop plus packing vs reference | 12.7% | −6.7% to 30.5% | 34/48 |
| **Packing vs specialized loop alone** | **3.7%** | **−8.4% to 20.4%** | **30/48** |
| Dense direct array vs reference | 33.2% | 20.8% to 43.9% | 47/48 |

The specialized loop changes key access, comparison and group-ID return. The 5.8% therefore covers several changes. The closest estimate for packing alone is the direct comparison with that specialized loop. Its additional benefit was modest and variable. The dense array eliminated hashing and probing entirely by using the known range 0–99,999. Obtaining safe bounds and handling sparse or unexpected keys remain open engineering costs. [Paired timing distributions](results/lookup/timings.csv) · [Trial driver](benchmark/integer/lookup/run.py)

## What this explains about the DuckDB gap

**Locality has a measurable effect within Java. The share of the gap attributable to the JVM remains unknown.** Reordering records for the same shuffled lookups saved 13.5% at 100k keys and 22.7% at 800k. Packing alone saved a median 3.7% of full-query time against the specialized loop, with losses in 18 of 48 rounds. The first test changes which records are nearby. The second changes how the lookup reaches them and increases the table's footprint.

The [combined benchmark](OPTIMIZATION.md) changed both lookup and SUM. Packed Trino took 202.4 ms against 300.8 ms for unmodified Trino and 136.5 ms for DuckDB. That **32.7%** Trino reduction cannot be credited to packing alone. Dense indexing had the strongest lookup-only result, yet in the combined experiment it beat packed in one of three runs and roughly tied stock in the third. These differences are why the three mechanisms need separate tests.

**Engineering priority.** Try the specialized INTEGER loop first as a comparison baseline. Then evaluate a packed index that replaces the old slot array. Measure the memory trade-off, cycles and cache refills on the same host. Use a direct array only when bounds are reliable, the range fits a memory budget and a fallback handles unexpected input. Test nulls, skew, sparse keys and larger tables before considering deployment.

**How to isolate the language effect.** Compare a Java `long[]` and a C++ array of 64-bit values with identical slot contents, hash function, probe order, load factor and output checks. Warm up both implementations and measure instructions, cycles and cache refills per successful lookup on the same CPU. This comparison remains open.

## Evidence and reproduction

- The local ARM64 diagnostic trace, lookup microbenchmark, randomized SQL study and combined engine test were separate experiments. The SQL server used a four-CPU quota and 3 GiB. The lookup-only SQL study used three JVMs, each with 12 warm-up and 16 measured rounds. The prefilled test used seeds 42–44, nine warm-ups and 14 measured rounds per size and JVM.
- The archived Graviton4 data came from a two-core m8g.large. Separate profiling passes sampled user-mode cycles, retired instructions and L2 data refills. Inlining, sampling delay and background JVM work limit method-level precision. The hardware observations cover stock Trino. No hardware counters were collected for the new combined prototypes.
- [Reproduction guide](REPRODUCING.md#integer-experiments) · [Recorded data and definitions](results/combined/README.md) · [Figure generator](docs/root_causes.py). Run `python3 check.py` to check the archived summaries and figures offline. The three figures can be regenerated with `python3 docs/root_causes.py`.
