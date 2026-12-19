"""Plot the three process medians for each variant, using a common latency scale."""
import csv
import statistics
from pathlib import Path

root = Path(__file__).resolve().parents[1]
with (root / "results/combined/per-process.csv").open() as f:
    rows = list(csv.DictReader(f))
labels = [
    ("duckdb", "DuckDB", "#087561"),
    ("packed", "Trino · packed", "#325995"),
    ("dense", "Trino · dense", "#8050a1"),
    ("stock", "Stock Trino", "#516075"),
]


def text(x, y, label, size=15, bold=False, anchor="start", color="#1a2d43"):
    weight = 650 if bold else 400
    print(f'<text x="{x}" y="{y}" text-anchor="{anchor}" fill="{color}" '
          f'font-size="{size}" font-weight="{weight}">{label}</text>')


print('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 920 356" role="img" '
      'aria-labelledby="title summary" font-family="system-ui, sans-serif">')
print('<title id="title">Latency on dispersed integer keys</title>')
print('<desc id="summary">Range and median of three process medians in milliseconds. '
      'DuckDB was fastest. Packed Trino beat stock Trino in all three grouped runs.</desc>')
print('<rect width="920" height="356" fill="#fafbfd" rx="12"/>')
text(24, 33, "Query latency on 11.8 million rows", 21, True)
text(24, 59, "Each dot is a process median. The larger dot marks the middle run by time. Lower is faster.", 15)
for col, (case, heading) in enumerate([("group", "GROUP BY · 100,000 keys"), ("sum", "Two sums")]):
    x0 = 177 + 374 * col
    text(x0, 99, heading, 17, True)
    for tick in range(0, 301, 100):
        x = x0 + tick * .88
        print(f'<path d="M{x} 113 V291" stroke="#d2dae5" />')
        text(x, 314, str(tick), 14, anchor="middle")
    text(x0 + 330, 314, "ms", 14, anchor="end")
    for i, (mode, label, color) in enumerate(labels):
        v = sorted(float(r["median_ms"]) for r in rows if r["case"] == case and r["engine"] == mode)
        assert len(v) == 3
        left, center, right = [round(x0 + value * .88, 2) for value in v]
        y = 136 + 45 * i
        if not col:
            text(24, y + 5, label, 16, True, color=color)
        print(f'<path d="M{left} {y} H{right}" stroke="{color}" stroke-opacity=".56" stroke-width="3"/>')
        for x in [left, right]:
            print(f'<circle cx="{x}" cy="{y}" r="4" stroke="{color}" stroke-width="2" fill="#fafbfd"/>')
        print(f'<circle cx="{center}" cy="{y}" r="6.5" fill="{color}"/>')
        text(x0 + 330, y + 5, f"{statistics.median(v):.1f}", 16, True, "end", color)
text(24, 342, "Trino 484 and DuckDB 2.0.1   ·   Local ARM64   ·   Four-CPU quota   ·   20 timed queries per point", 14)
print('</svg>')
