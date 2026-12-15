"""Produce the SQL comparison chart from the archived medians."""
import csv
import math
from pathlib import Path
import sys


def draw(path):
    with Path(path).open(newline="") as handle:
        timings = {(r["case"], r["engine"]):float(r["median_ms"])
                   for r in csv.DictReader(handle) if r["fork"] == "all"}
    cases = [("sum","SUM"), ("100k","100k groups"), ("3.2M","3.2M groups"), ("6.4M","6.4M groups")]
    engines = [("original","Trino","#436288"),("guarded","Guarded","#6a50b5"),("duckdb","DuckDB","#067866")]
    step = max(25, math.ceil(max(timings.values())/400) * 100)
    xmax = step*4
    x0, span = 246, 598
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="936" height="523" viewBox="0 0 936 523" role="img" aria-labelledby="title desc">',
        '<title id="title">SQL latency for Trino 484, guarded Trino and DuckDB 2.0.1</title>',
        '<desc id="desc">Bar length is median wall time in milliseconds. Each engine ran each query 24 times after warm-up. Shorter bars are faster.</desc>',
        '<rect width="936" height="523" rx="12" fill="#f8fafc"/>',
        '<g font-family="Arial, Helvetica, sans-serif" font-size="17" fill="#142e42">',
        '<text x="24" y="36" font-size="25" font-weight="bold">Time to return the SQL result</text>',
        '<text x="24" y="63" fill="#405a70">Median of 24 runs per query · ARM64 · Four-CPU quota · 3 GiB per engine</text>',
    ]
    for i in range(5):
        x = x0 + span*i/4
        lines.append(f'<path d="M{x},105V506" fill="none" stroke="#ccd5de"/>')
        lines.append(f'<text text-anchor="middle" x="{x}" y="94" font-size="16" fill="#48647a">{i*step} ms</text>')
    for i,(key,label) in enumerate(cases):
        y = 132 + i*99
        if i:
            lines.append(f'<path d="M24,{y-25}H910" fill="none" stroke="#d2dce5"/>')
        lines.append(f'<text x="24" y="{y+31}" font-size="18" font-weight="bold">{label}</text>')
        for j,(name,legend,color) in enumerate(engines):
            value=timings[key,name]
            w = span*value/xmax
            if not 0 <= w <= span:
                raise ValueError("Bar exceeds x-axis range")
            cy = y + 25*j
            lines.extend([
                f'<text x="{x0-15}" y="{cy+6}" text-anchor="end" fill="{color}">{legend}</text>',
                f'<rect x="{x0}" y="{cy-8}" width="{w:.3f}" height="16" rx="2" fill="{color}"/>',
                f'<text x="{x0+w+10:.3f}" y="{cy+6}">{value:.1f}</text>',
            ])
    return "\n".join([*lines,'</g>','</svg>',''])


if __name__=="__main__":
    here=Path(__file__).resolve().parent
    table=sys.argv[1] if len(sys.argv)>1 else here.parent/'results'/'three-way'/'summary.csv'
    print(draw(table),end="")
