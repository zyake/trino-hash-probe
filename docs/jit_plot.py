"""Draw Trino elapsed time per execution from the archived JVM runs."""
import json
from pathlib import Path
from statistics import median

RUNS = Path(__file__).resolve().parents[1] / "results" / "jit" / "runs"
MODES = [
    ("c1", "C1 only", "#a94c13", "8 4"),
    ("default", "Default", "#21568a", "none"),
    ("inline", "Force inline", "#00866d", "4 3"),
]


def series(case, mode):
    runs = []
    for fork in range(1, 4):
        path = RUNS / f"{mode}-{fork}.jsonl"
        records = [json.loads(line) for line in path.read_text().splitlines()]
        runs.append([r["server_ms"] for r in records if r["case"] == case])
    assert all(len(values) == 36 for values in runs)
    return [median(values) for values in zip(*runs)]


def draw():
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="936" height="400" viewBox="0 0 936 400" role="img" aria-labelledby="title desc">',
        '<title id="title">Trino 484 query latency from first execution through warm-up</title>',
        '<desc id="desc">Median server elapsed time at each execution across three JVMs. The measured window starts at execution 17. Default and forced inlining converge well below C1 only. The two panels use different vertical scales.</desc>',
        '<rect width="936" height="400" fill="#f8fafc" rx="12"/>',
        '<g font-family="Arial, Helvetica, sans-serif" font-size="16" fill="#142e42">',
        '<text x="22" y="34" font-size="23" font-weight="bold">Query latency as HotSpot warms up</text>',
        '<text x="22" y="62">Median elapsed time (ms) across three JVMs per setting · Local ARM64 · Four-CPU quota</text>',
    ]
    for i, (_, label, color, dash) in enumerate(MODES):
        x = 503 + 133 * i
        out.append(f'<path d="M{x} 27h29" stroke="{color}" stroke-width="3" stroke-dasharray="{dash}"/>')
        out.append(f'<text x="{x + 35}" y="32">{label}</text>')
    for left, case, label, limit in [(66, "sum", "Two SUMs", 600), (530, "group", "100k groups + top 10", 1600)]:
        width, top, height = 374, 144, 186
        split = width * 15.5 / 35
        out.extend([
            f'<text x="{left}" y="100" font-size="20" font-weight="bold">{label}</text>',
            f'<rect x="{left}" y="{top}" width="{split:.2f}" height="{height}" fill="#e3eaf1"/>',
            f'<text x="{left + 38}" y="130">Warm-up</text>',
            f'<text x="{left + 222}" y="130">Measured</text>',
        ])
        for k in range(5):
            y = top + height * k / 4
            out.append(f'<path d="M{left} {y}h{width}" stroke="#c4d1db"/>')
            out.append(f'<text x="{left - 9}" y="{y + 5}" text-anchor="end">{limit * (4 - k) // 4}</text>')
        for n in [1, 8, 16, 24, 30, 36]:
            x = left + width * (n - 1) / 35
            out.append(f'<text x="{x:.2f}" y="354" text-anchor="middle">{n}</text>')
        for mode, _, color, dash in MODES:
            values = series(case, mode)
            assert 0 <= min(values) <= max(values) <= limit
            points = " ".join(f"{left + width * i / 35:.2f},{top + height * (1 - v / limit):.2f}"
                              for i, v in enumerate(values))
            out.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2.8" stroke-linejoin="round" stroke-dasharray="{dash}"/>')
    out.append('<text x="468" y="385" text-anchor="middle">Execution number for each query</text></g></svg>')
    return "\n".join(out)


if __name__ == "__main__":
    print(draw())
