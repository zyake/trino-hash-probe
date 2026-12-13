"""Build the README figure from a paired.csv summary using only the standard library."""

import csv
from pathlib import Path
import sys


def draw(summary):
    with Path(summary).open(newline="") as stream:
        rows = [r for r in csv.DictReader(stream) if r["test"] == "scale" and r["fork"] == "all"]
    rows.sort(key=lambda row: int(row["groups"]))
    if len(rows) != 7 or any(int(r["n"]) != 48 for r in rows):
        raise ValueError("Expected seven table sizes with 48 pairs each")

    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="920" height="420" viewBox="0 0 920 420" role="img" aria-labelledby="title description">',
        '<title id="title">Trino 484 lookup time with early bucket reads</title>',
        '<desc id="description">Median paired change in nanoseconds per row for random lookups of existing integer keys. Negative means faster. Each row uses 48 pairs.</desc>',
        '<rect width="920" height="420" rx="12" fill="#f7f9fc"/>',
        '<g font-family="system-ui, sans-serif" fill="#142d43">',
        '<text x="26" y="38" font-size="24" font-weight="600">Lookup time with early bucket reads</text>',
        '<text x="26" y="65" font-size="16" fill="#415871">Median paired change · 48 pairs per size · ARM64</text>',
        '<g font-size="16" font-weight="600">',
        '<text x="26" y="108">Groups</text>',
        '<text x="184" y="108" fill="#08675e">← Faster</text>',
        '<text x="640" y="108" text-anchor="middle">0%</text>',
        '<text x="800" y="108" text-anchor="end" fill="#983e12">Slower →</text>',
        '<text x="893" y="108" text-anchor="end">Wins</text>',
        '</g>',
        '<path d="M26,120H894" stroke="#c6d3e1"/>',
        '<path d="M640,126V403" stroke="#617386" stroke-width="1.5"/>',
    ]
    for i, row in enumerate(rows):
        change = float(row["paired_pct_median"])
        y = 145 + 40 * i
        width = abs(change) * 10
        end = 640 + 10 * change
        left = min(640, end)
        color = "#087d70" if change < 0 else "#bb531e"
        anchor = "end" if change < 0 else "start"
        tx = end + (-10 if change < 0 else 10)
        if not 170 <= tx <= 743:
            raise ValueError("Change exceeds the chart area")
        label = f"{change:+.1f}%".replace("-", "−")
        parts.extend([
            f'<text x="26" y="{y+6}" font-size="17">{int(row["groups"]):,}</text>',
            f'<rect x="{left:.2f}" y="{y-10}" width="{width:.2f}" height="20" rx="3" fill="{color}"/>',
            f'<text x="{tx:.2f}" y="{y+6}" text-anchor="{anchor}" font-size="17" font-weight="600">{label}</text>',
            f'<text x="893" y="{y+6}" text-anchor="end" font-size="17">{row["wins"]}/{row["n"]}</text>',
        ])
    return "\n".join([*parts, "</g>", "</svg>", ""])


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    data = sys.argv[1] if len(sys.argv) > 1 else root / "results" / "paired.csv"
    print(draw(data), end="")
