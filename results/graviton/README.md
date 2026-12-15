# Graviton4 measurement notes

The [comparison report](../../COMPARISON.md) uses three sets of measurements from December 13, 2026. All used Trino 484, with DuckDB 2.0.1 for the cross-engine comparison. Each engine ran alone on both cores of a Graviton4 m8g.large with a 3 GiB container limit. Trino ran a coordinator and worker in one JVM with Hive over local storage. DuckDB ran a persistent two-thread CLI. Neither engine in this dataset includes the early-read patch.

All data is synthetic. Each layout contains 11,796,480 rows and 100,000 customer IDs in 16 uncompressed Parquet files with 96 row groups. The two INT32 columns total 94,395,232 file bytes per layout. The [generator](../../benchmark/layouts.py) preserves the rows while changing key order. The grouped query returns the ten largest revenue totals with ties broken by key. The control returns two scalar sums.

## Engine counters

[Trino](trino.jsonl) and [DuckDB](duck.jsonl) each ran nine warm-up rounds and 20 measured rounds, in the same randomized query schedule. Each line contains the round, query index (0 grouped, 1 scalar), layout, elapsed milliseconds, Trino exchange input bytes if available, and event readings. Layouts are dispersed, sorted per row group, sorted per file and globally sorted.

Linux perf counted user-mode work in the engine's cgroup across both cores. Each reading holds the scaled count and the minimum fraction of time running in basis points. The counters include engine background work and exclude kernel execution and the external driver. The driver timed result retrieval over local HTTP for Trino and CLI file output for DuckDB.

Four event pairs rotated over 20 rounds, giving five observations per metric per condition. Arm PMUv3 events included cycles (0x11), retired instructions (0x08), L1 data refills (0x03) and L2 data refills (0x17). [Summary medians](engines.csv) divide the event totals by the number of input records. A cache refill can be served by another cache level.

## Trino schema controls

[Paired trial records](pairs.jsonl) use a separate JVM. Each line holds round, case, elapsed time, server time, reported CPU time, physical input bytes, exchange input bytes and counters. Times are milliseconds. Each condition ran 12 warm-up rounds (negative indices) followed by 20 randomized pairs. All recorded inputs and grouped exchange volumes were equal within each comparison. [Summaries](controls.csv) use the median of each condition. The [plans](plans/) show the original and reader-widening paths.

## Trino stack samples

Async-profiler 4.6 sampled user-mode Arm retired instructions on all JVM threads at periods of 3,000,017 and 3,511,009 events in two passes. Timing and counter trials ran separately from stack sampling. Sampling delay, inlining, runtime compilation and changes across processes limit exact attribution.

[Signatures](signatures.csv) are compact counts of stacks with the listed method markers, in priority order. A stack appears once. For example, a key-comparison sample also contains its parent match and probe methods. The first marker determines its category in [the profile](profile.csv). Group-ID work combines key comparison, other matching, new groups, other probes and other group-ID work. Other includes stacks without any selected marker. Category labels describe the observed frames, so reader samples alone do not quantify every scan cost.

Run `python3 docs/instructions.py --check` from the repository root to recalculate the three CSV summaries. The original folded JVM profiles are excluded. The optional `--extract DIRECTORY` mode rebuilds signatures from the four original collapsed files if available. Running the local Docker benchmark does not reproduce these EC2 counters.
