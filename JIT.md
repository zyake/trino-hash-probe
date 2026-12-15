# Does HotSpot need help with Trino 484 hash lookups?

**Keep the default tiered JIT for these queries.** Limiting HotSpot to level 1 increased median elapsed time to 3.89× the default for two sums and 2.52× for grouping. Forcing four hash methods inline reduced the grouped median by 2.5%, but one of three runs got slower. Over the last ten executions the difference narrowed to **0.5 ms**.

![Median elapsed time by execution for both queries. C1 starts fast but levels off well above the default and forced inlining curves.](docs/jit.svg)

The chart takes the median across three JVMs at each execution. The table below summarizes each JVM first, then takes the median across JVMs. The first 16 executions of each query are warm-up.

## Elapsed time and query CPU

| Workload | JVM | First query (ms) | Measured elapsed (ms) | Change | Query CPU (ms) | Change | Last 10 elapsed (ms) |
|---|---|---:|---:|---:|---:|---:|---:|
| 100k groups + top 10 | Default | 1,567 | 296.5 | — | 789 | — | 286 |
| 100k groups + top 10 | Force inline | 1,594 | 289 | -2.5% | 738 | -6.5% | 285.5 |
| 100k groups + top 10 | C1 only | 1,019 | 746 | +151.6% | 2,753.5 | +249.0% | 745.5 |
| Two SUMs | Default | 559 | 101.5 | — | 234.5 | — | 103.5 |
| Two SUMs | Force inline | 560 | 106.5 | +4.9% | 237.5 | +1.3% | 101.5 |
| Two SUMs | C1 only | 457 | 394.5 | +288.7% | 1,492 | +536.2% | 391.5 |

Lower is better. Each measured cell takes a median of 20 executions per JVM, then the median of three JVMs. Percentages compare those medians with the default. The last column repeats the calculation on the final ten. First query means the first execution of that SQL after setup and ANALYZE. It excludes JVM startup and can include compilation, planning and cache effects.

## How repeatable was the change?

| Forced inlining vs default | Run 1 | Run 2 | Run 3 |
|---|---:|---:|---:|
| 100k groups + top 10 · elapsed | -1.1% | +8.5% | -2.5% |
| 100k groups + top 10 · CPU | -7.5% | +10.2% | -7.3% |
| 100k groups + top 10 · last 10 elapsed | +0.9% | +7.9% | -2.1% |
| Two SUMs · elapsed | +3.5% | +47.8% | -9.0% |
| Two SUMs · CPU | +1.3% | +40.7% | -27.2% |
| Two SUMs · last 10 elapsed | -5.8% | +19.6% | -9.0% |

Each run uses matching query order across the three JVM settings. The JVMs execute sequentially. Percent changes in this table compare each pair separately. The median of paired percentages can differ from the percentage change between the summary medians. The two-SUM query bypasses the group lookup and serves as a control for unrelated drift.

**The speedup did not hold up across runs.** Grouped elapsed time improved in two pairs and regressed in one. The difference between the summary medians narrowed to 0.5 ms in the final ten executions. The control query also varied substantially. With three JVMs per setting, this experiment supports keeping the default and leaves small effects unresolved.

**First execution and repeated execution favor different settings.** C1 had the lowest median first execution time on both queries. The higher optimization tiers paid off on repeated queries. A single query on a newly started server would give a misleading picture of sustained performance.

## What HotSpot actually compiled

Trino generates JVM bytecode for projection and aggregation. HotSpot compiles frequently executed bytecode to native code. Inlining puts a callee’s code inside the caller, giving the compiler a chance to eliminate calls and optimize across them. The [lookup algorithm](benchmark/original/FlatHash.java#L257-L316) stays the same. The generated machine code can change.

```text
GetNonDictionaryGroupIdsWork.process
  └─ FlatHash.putIfAbsent
       └─ getIndex
            └─ matchInVector       checks eight control bytes
                 └─ valueIdentical    checks a candidate key
                      └─ generated FlatHashStrategy.valueIdentical
```

| JVM | Projection | Aggregation loop | Group ID loop | putIfAbsent | getIndex | matchInVector | valueIdentical |
|---|---:|---:|---:|---|---|---|---|
| Default 1 | 4 | 4 | 4 | hot | hot | hot | declined |
| Default 2 | 4 | 4 | 4 | hot | hot | hot | declined |
| Default 3 | 4 | 4 | 4 | hot | hot | hot | declined |
| Force inline 1 | 4 | 4 | 4 | forced | forced | forced | forced |
| Force inline 2 | 4 | 4 | 4 | forced | forced | forced | forced |
| Force inline 3 | 4 | 4 | 4 | forced | forced | forced | forced |
| C1 only 1 | 1 | 1 | 1 | declined | absent | absent | absent |
| C1 only 2 | 1 | 1 | 1 | declined | absent | absent | absent |
| C1 only 3 | 1 | 1 | 1 | declined | absent | absent | absent |

All three default JVMs reached level 4 in each loop. In the last recorded grouping compilation, HotSpot already inlined the first three methods in all three JVMs. It declined to inline the 124-byte `valueIdentical` method because it had already compiled it as a medium-sized method. All three forced runs inlined it. Compare [the default trace](results/jit/runs/default-1.inlining) with [the forced trace](results/jit/runs/inline-1.inlining).

The first three values show the highest level observed in the post-run compiled method list. The last four show the last matching entry in the filtered inlining trace of the group ID loop. “Hot” means HotSpot chose to inline. “Forced” means it honored a directive. “Declined” means an out-of-line call remained at that site. “Absent” means the nested site was not reported in the caller trace. Decisions can differ across compilations or other call sites. These snapshots cannot tell us exactly when a tier took effect or how long a particular method ran.

The C1-only control still compiles code and changes profiling behavior across the JVM. Its timing difference covers the entire compilation policy. The forced setting requests all four methods together, so this test cannot assign the effect to one method.

## Test design

- Local ARM64 Linux Docker VM on macOS, 4 CPU quota and 3 GiB memory for one stock Trino 484 server at a time. Corretto 25.0.5.1+2-LTS, G1 GC. No Trino source or JAR changes. The client runs in another container on the server’s isolated network.
- The [original benchmark](COMPARISON.md) supplied the deterministic dispersed dataset and expected answers. The files hold 11,796,480 rows in 16 uncompressed, plain-encoded Parquet files with two INTEGER columns. DuckDB generated and validated the data. Only Trino was timed.
- The queries in [queries.json](benchmark/queries.json) use the sum and group entries. The grouped query orders revenue descending with a customer ID tie-break and returns ten rows. Every execution checked the complete returned result and processed row count. Setup verified ANALYZE returned the expected row count.
- The order was default → inline → C1, inline → C1 → default, then C1 → default → inline. Each JVM ran both queries once per round in seeded random order. There were 16 warm-up and 20 measured rounds per JVM, giving 288 warm-up and 360 measured executions. The raw logs label warm-up rounds −16 through −1 and measured rounds 0 through 19.
- Server elapsed time and cumulative query CPU come from Trino statement statistics. CPU sums work across threads and can exceed elapsed time. It does not measure all JVM activity. The client also recorded wall time. No instruction counts, hardware cache misses or compiler-thread CPU were measured here. The earlier EC2 measurements are a separate experiment.
- Each configuration enabled identical method-scoped inlining diagnostics. The default retained the stock optimization policy. C1 used `-XX:TieredStopAtLevel=1`. The forced setting added one `-XX:CompileCommand=inline,io.trino.operator.FlatHash::<method>` directive per method above. See [OpenJDK tier definitions](https://github.com/openjdk/jdk/blob/jdk-25-ga/src/hotspot/share/compiler/compilerDefinitions.hpp#L51-L58) and the [Java 25 compiler command options](https://docs.oracle.com/en/java/javase/25/docs/specs/man/java.html#advanced-jit-compiler-options-for-java).

## Reproduce and inspect

From the repository root, run `python3 check.py` to verify the archived results offline or `bash benchmark/jit/reproduce.sh` for a fresh benchmark. See the [Docker requirements and workflow](REPRODUCING.md#compare-trino-jit-settings).

[Per-JVM results](results/jit/by-jvm.csv) · [Summary](results/jit/summary.csv) · [Compiler evidence](results/jit/compilation.csv) · [Data validation](results/jit/checks.txt) · [Raw runs](results/jit/runs/)

Each run includes a `.jsonl` query log, `.jvm` configuration, `.flags` settings, `.code` method list and `.inlining` trace.
