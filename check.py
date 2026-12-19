"""Check benchmark patches and reproduce the published summaries and charts offline."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"


def run_check():
    if os.environ.get("PYTHONOPTIMIZE") or not __debug__:
        raise SystemExit("Run without Python optimization so the benchmark assertions are active.")
    with tempfile.TemporaryDirectory(prefix="trino-hash-probe-") as tmp:
        base = Path(tmp).resolve()
        lab = base / "benchmark"
        lab.mkdir()
        shutil.copytree(ROOT / "patches", base / "patches")
        shutil.copytree(ROOT / "benchmark" / "original", lab / "original")
        for name in ["verify.sh", "analyze.sh", "SOURCES.sha256", "summary.py",
                     "large_summary.py", "pairs_summary.py"]:
            shutil.copyfile(ROOT / "benchmark" / name, lab / name)
        shutil.copytree(RESULTS / "runs", lab / "runs")

        subprocess.run(["bash", "verify.sh"], cwd=lab, check=True)
        subprocess.run(["bash", "analyze.sh"], cwd=lab, stdout=subprocess.DEVNULL, check=True)
        for name in ["summary.csv", "trials.csv", "paired.csv", "large.csv"]:
            if (lab / name).read_bytes() != (RESULTS / name).read_bytes():
                raise ValueError(f"Regenerated {name} differs from the published data")
        print("All four summaries match the captured trials.")

        for prefix, groups in [("", 3200000), ("wide-", 6400000)]:
            digest = (lab / "runs" / f"{prefix}oracle.sha256").read_text().split()[0]
            log = (RESULTS / f"{prefix}diagnostic.log").read_text()
            expected = f"All {groups} ordered group rows match DuckDB SHA-256 {digest}"
            for mode in ["original", "guarded"]:
                if f"Checking {mode}\n{expected}" not in log:
                    raise ValueError(f"Missing {mode} result digest for {groups} keys")
        print("Recorded group-result digests match the DuckDB references.")

        chart = subprocess.check_output([sys.executable, ROOT / "docs" / "plot.py", lab / "paired.csv"])
        if chart != (ROOT / "docs" / "lookup-time.svg").read_bytes():
            raise ValueError("The README chart differs from the published data")
        print("The lookup chart matches the regenerated data.")
        subprocess.run([sys.executable, ROOT / "benchmark" / "three_summary.py",
                        RESULTS / "three-way", "--check"], check=True)
        sql_chart = subprocess.check_output([sys.executable, ROOT / "docs" / "three_way_plot.py"])
        if sql_chart != (ROOT / "docs" / "three-way.svg").read_bytes():
            raise ValueError("SQL latency chart differs from the published data")
        print("The three-way SQL chart matches the regenerated data.")
        subprocess.run([sys.executable, ROOT / "docs" / "instructions.py", "--check"], check=True)

        jit = base / "jit"
        shutil.copytree(RESULTS / "jit" / "runs", jit / "runs")
        subprocess.run([sys.executable, ROOT / "benchmark" / "jit" / "summarize.py"],
                       cwd=jit, stdout=subprocess.DEVNULL, check=True)
        for name in ["summary.csv", "by-jvm.csv", "compilation.csv"]:
            if (jit / name).read_bytes() != (RESULTS / "jit" / name).read_bytes():
                raise ValueError(f"Regenerated JIT {name} differs from the published data")
        jit_chart = subprocess.check_output([sys.executable, ROOT / "docs" / "jit_plot.py"])
        if jit_chart != (ROOT / "docs" / "jit.svg").read_bytes():
            raise ValueError("JIT warm-up chart differs from the archived timings")
        print("JIT summaries and warm-up chart match all nine JVM runs.")
        subprocess.run([sys.executable, ROOT / "benchmark" / "integer" / "check.py"], check=True)


if __name__ == "__main__":
    run_check()
