"""Recalculate the Graviton4 comparison. No AWS access or external packages required."""
import argparse
from collections import Counter
import csv
import io
import json
from pathlib import Path
import statistics as st
import re

DATA = Path(__file__).resolve().parents[1] / "results/graviton"
N = 11_796_480
# Each stack is counted in the first matching category. Retain the full match
# signature so the allocation and any overlaps can be audited without raw stacks.
FRAMES = [
    ("key_compare", "FlatHash.valueIdentical"),
    ("other_match", "FlatHash.matchInVector"),
    ("new_group", "FlatHash.addNewGroup"),
    ("other_probe", "FlatHash.putIfAbsent"),
    ("other_group_id", "FlatGroupByHash$GetNonDictionaryGroupIdsWork.process"),
    ("projection", "PageProjectionWork.process"),
    ("sum_loop", "AggregationLoop.invoke"),
    ("group_output", "InMemoryHashAggregationBuilder.lambda$buildResult$0"),
    ("reader", "ParquetReader.readPrimitive"),
    ("jit", "CompileBroker::compiler_thread_loop"),
]


def ensure(ok, what):
    if not ok:
        raise ValueError(what)


def write(name, rows, check):
    buf = io.StringIO()
    out = csv.DictWriter(buf, fieldnames=rows[0], lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
    path = DATA / name
    if check:
        ensure(buf.getvalue() == path.read_text(), f"Regenerated {name} differs")
    else:
        path.write_text(buf.getvalue())


def extract(directory):
    """Optional extraction from async-profiler collapsed stacks, two passes per query."""
    out = []
    for query in ("sum","group"):
        for run in (0,1):
            signatures = Counter()
            path = directory / f"{query}-r08-{run}.txt"
            for line in path.read_text(errors="replace").splitlines():
                if line.strip():
                    stack, count = line.rsplit(" ",1)
                    stack = re.sub(r"[./]0x[0-9a-fA-F]{6,}", "", stack)
                    stack = re.sub(r"_\d{8}_\d{6}_\d+", "", stack)
                    signature = "|".join(name for name, frame in FRAMES if frame in stack)
                    signatures[signature or "other"] += int(count)
            for name, count in sorted(signatures.items()):
                out.append(dict(query=query,run=run,frames=name,samples=count))
    write("signatures.csv",out,False)


def profiles():
    with (DATA/"signatures.csv").open() as f:
        signatures=list(csv.DictReader(f))
    rows=[]
    for query, expected in [("sum",23775),("group",25715)]:
        counts = [Counter(),Counter()]
        for record in signatures:
            if record["query"] == query:
                counts[int(record["run"])][record["frames"].split("|")[0]] += int(record["samples"])
        pooled = counts[0]+counts[1]
        ensure(sum(pooled.values()) == expected, query)
        for stage,n in pooled.most_common():
            rows.append(dict(query=query,stage=stage,pass_1=counts[0][stage],pass_2=counts[1][stage],
                             samples=n,total=expected,percent=round(n*100/expected,3)))
    return rows


def load(name):
    return [json.loads(line) for line in (DATA/name).read_text().splitlines()]


def event(rows, key):
    counts = [r[-1][key] for r in rows if key in r[-1]]
    ensure(len(counts)==len(rows)//4 and all(n>0 and active>=9500 for n,active in counts),key)
    return round(st.median(n for n,_ in counts)/N,4)


def engines():
    rows=[]
    for engine in ("trino","duck"):
        data=load(engine+".jsonl")
        ensure(len(data)==160,engine)
        for query,name in enumerate(["group","sum"]):
            for layout in ("dispersed","bygroup","byfile","bykey"):
                runs=[r for r in data if r[1]==query and r[2]==layout]
                ensure(sorted(r[0] for r in runs)==list(range(20)),(query,layout))
                rows.append(dict(engine=engine,query=name,layout=layout,latency_ms=round(st.median(r[3] for r in runs),4),
                                 instructions_per_row=event(runs,"instructions"),cycles_per_row=event(runs,"cycles"),
                                 l1d_refills_per_row=event(runs,"L1D_refill"),l2d_refills_per_row=event(runs,"L2D_refill"),
                                 exchange_input_bytes=st.median(r[4] for r in runs) if engine=="trino" else ""))
    return rows


def controls():
    data=load("pairs.jsonl")
    rows=[]
    for query in ("sum","group"):
        previous=None
        for label in (query,query+"_decode"):
            runs=sorted(r for r in data if r[0]>=0 and r[1]==label)
            ensure([r[0] for r in runs]==list(range(20)), label)
            ensure(all(r[5]==95162688 and r[-1]["instructions"][1]==10000 for r in runs),label)
            values=[r[-1]["instructions"][0]/N for r in runs]
            row=dict(query=label,instructions_per_row=round(st.median(values),4),
                     latency_ms=round(st.median(r[2] for r in runs),4),bytes_read=runs[0][5],
                     exchange_bytes=runs[0][6],fewer_instructions_pairs="")
            ensure(all(r[6]==runs[0][6] for r in runs),label)
            if previous is not None:
                ensure(rows[-1]["exchange_bytes"]==row["exchange_bytes"],label)
                row["fewer_instructions_pairs"]=sum(a>b for a,b in zip(previous,values))
            previous=values
            rows.append(row)
    return rows


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    action=parser.add_mutually_exclusive_group()
    action.add_argument("--extract",type=Path,help="Optional directory of original folded profiles")
    action.add_argument("--check",action="store_true",help="Verify summary files without writing")
    args=parser.parse_args()
    if args.extract:
        extract(args.extract)
    write("engines.csv",engines(),args.check)
    write("controls.csv",controls(),args.check)
    write("profile.csv",profiles(),args.check)
    print("Verified 320 cross-engine trials, 80 measured control queries and 49,490 instruction samples.")
