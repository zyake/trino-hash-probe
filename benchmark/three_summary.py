"""Validate the captured three-engine runs and summarize warm steady-state queries."""
import argparse
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
from statistics import median, quantiles

CASES = ("sum", "100k", "3.2M", "6.4M")
MODES = ("original", "guarded", "duckdb")
ROUNDS = range(-6, 8)


def check(condition, detail):
    if not condition:
        raise ValueError(detail)


def load_data(folder):
    queries = json.loads((folder / "queries.json").read_text())
    check(set(queries) == set(CASES), queries.keys())
    digests = {
        case: sha256(json.dumps(expected, separators=(",", ":")).encode()).hexdigest()
        for case, (_, expected, _) in queries.items()
    }
    files = (folder / "parquet.sha256").read_text().splitlines()
    check(len(files) == 18 and len({s.split()[1] for s in files}) == 18, "Expected 18 input files")
    results = []
    slots = {mode: set() for mode in MODES}
    for fork in range(1, 4):
        schedules = set()
        positions = set()
        for mode in MODES:
            tag = f"{fork}-{mode}"
            info = json.loads((folder / f"{tag}.json").read_text())
            measurements = (folder / f"{tag}.jsonl").read_text().splitlines()
            rows = [json.loads(line) for line in measurements]
            check(len(rows) == len(ROUNDS)*len(CASES), tag)
            check({(r["round"], r["case"]) for r in rows} ==
                  {(i, case) for i in ROUNDS for case in CASES}, tag)
            if mode == "duckdb":
                check(info["version"].startswith("v2.0.1,4,"), tag)
            else:
                check(info["version"] == "484" and info["task_concurrency"] == "4", tag)
                check(info["guarded"] == (mode == "guarded"), tag)
            slot = rows[0]["slot"]
            positions.add(slot)
            slots[mode].add(slot)
            schedules.add(tuple((r["round"], r["case"]) for r in rows))
            for r in rows:
                check((r["mode"],r["fork"],r["slot"]) == (mode,fork,slot), tag)
                check(r["sha256"] == digests[r["case"]], f"{tag} result mismatch")
                check(r["ms"] > 0 and r["cpu_ms"] > 0, tag)
                if mode != "duckdb":
                    check(r["spilled"] == 0 and r["input_rows"] == queries[r["case"]][2], tag)
                if r["round"] >= 0:
                    results.append(r)
        check(positions == {1,2,3} and len(schedules) == 1, fork)
    check(all(occupied == {1,2,3} for occupied in slots.values()), slots)
    check(len(results) == 288, len(results))
    return results


def summaries(results):
    data = []
    contrasts = []
    for case in CASES:
        for fork in ("all",1,2,3):
            subset = [r for r in results if r["case"] == case and (fork == "all" or r["fork"] == fork)]
            medians = {}
            for mode in MODES:
                group = [r for r in subset if r["mode"] == mode]
                times = [r["ms"] for r in group]
                cpu = [r["cpu_ms"] for r in group]
                q1, mid, q3 = quantiles(times, n=4, method="inclusive")
                medians[mode] = mid
                data.append(dict(case=case, fork=fork, engine=mode, n=len(group),
                                 p25_ms=round(q1,3), median_ms=round(mid,3), p75_ms=round(q3,3),
                                 median_cpu_ms=round(median(cpu),3)))
            a,b,d = [medians[m] for m in MODES]
            contrasts.append(dict(case=case, fork=fork, original_over_duckdb=round(a/d,4),
                                  guarded_over_duckdb=round(b/d,4),
                                  guarded_change_pct=round((b/a-1)*100,3),
                                  gap_closed_pct=round(100*(a-b)/(a-d),3) if a>d else ""))
    return data, contrasts


def as_csv(rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode()


def check_full_results(folder):
    with (folder / "groups.csv").open(newline="") as source:
        rows = list(csv.DictReader(source))
    check(len(rows) == 9, "Expected three engines and three group counts")
    oracle = (folder / "duckdb-checks.txt").read_text().splitlines()
    for table, count in [("dispersed",100000), ("many",3200000), ("wide",6400000)]:
        selected = [r for r in rows if r["table"] == table]
        check({r["engine"] for r in selected} == set(MODES), table)
        check(all(int(r["groups"]) == count for r in selected), table)
        checksums = {r["sha256"] for r in selected}
        check(len(checksums) == 1, f"Disagreement for {table}")
        reference = f"/bench/groups-{table}.csv"
        check([str(count),reference] in [s.split() for s in oracle], table)
        check([next(iter(checksums)),reference] in [s.split() for s in oracle], table)
    verified = (folder / "inputs-rechecked.txt").read_text().splitlines()
    check(len(verified) == 18 and all(v.endswith("OK") for v in verified), "Inputs changed")
    print("Sorted checksums agree on all 9,700,000 groups. All 18 Parquet hashes were rechecked.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--check", action="store_true", help="Verify published files without writing")
    opts = parser.parse_args()
    results = load_data(opts.folder)
    if opts.check:
        check_full_results(opts.folder)
    data, comparisons = summaries(results)
    for file,rows in [("summary.csv", data),("comparisons.csv", comparisons)]:
        dest = opts.folder / file
        payload = as_csv(rows)
        if opts.check:
            check(dest.read_bytes() == payload, f"Check failed for {file}")
        else:
            dest.write_bytes(payload)
    print("Validated the query schedules, all 504 results and 288 measured trials.")
    for case in CASES:
        a,b,d = [r["median_ms"] for r in data if r["case"] == case and r["fork"] == "all"]
        print(f"{case:5}  original {a:8.2f} ms   guarded {b:8.2f} ms   DuckDB {d:8.2f} ms")


if __name__ == "__main__":
    main()
