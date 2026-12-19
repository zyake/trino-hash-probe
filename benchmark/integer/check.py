"""Check the INTEGER experiments in a temporary directory without starting Docker."""
import csv
import hashlib
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parents[1]
results = root / "results"


def check_study(work, study, data, scripts, outputs):
    directory = work / study
    directory.mkdir()
    subprocess.run(["bash", here / "stage.sh", study], cwd=directory, check=True)
    for f in (results / data).iterdir():
        if f.name in outputs:
            continue
        shutil.copyfile(f, directory / "runs" / f.name)
    for script in scripts:
        subprocess.run([sys.executable, "-B", script], cwd=directory, check=True, stdout=subprocess.DEVNULL)
    for output in outputs:
        rebuilt = (directory if study == "sum" else directory / "runs") / output
        if rebuilt.read_bytes() != (results / data / output).read_bytes():
            raise ValueError(f"{study} summary differs from the captured results in {output}")
    print(f"{study} results match the archived trials.")


def check_controls():
    def rows(name):
        with (results / "vectorization" / name).open() as stream:
            return list(csv.DictReader(stream))
    samples = rows("per_process.csv")
    for change in rows("changes.csv"):
        ms = []
        for state in ("on", "off"):
            values = [float(r["ms"]) for r in samples
                      if r["mode"] == change[state] and r["case"] == change["case"]]
            assert len(values) == 4
            ms.append(statistics.median(values))
        assert abs(100 * (ms[1] / ms[0] - 1) - float(change["ms_pct"])) < 1e-5


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable the data checks.")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        check_study(work, "combined", "combined", ["summarize.py"], ["summary.csv", "per-process.csv"])
        check_study(work, "lookup", "lookup", ["trace_summary.py", "verify.py"],
                    ["locality-summary.csv", "trace-summary.csv", "timings.csv"])
        check_study(work, "sum", "direct-sum", ["verify.py"], ["local.csv"])
        for line in (here / "SOURCES.sha256").read_text().splitlines():
            expected, name = line.split()
            if hashlib.sha256((work / name).read_bytes()).hexdigest() != expected:
                raise ValueError(f"Source fingerprint mismatch for {name}")
    check_controls()
    subprocess.run([sys.executable, root / "docs/root_causes.py", "--check"], check=True)
    chart = subprocess.check_output([sys.executable, root / "docs/integer_plot.py"])
    if chart != (root / "docs/integer.svg").read_bytes():
        raise ValueError("Unexpected INTEGER latency chart")
    print("INTEGER source fingerprints, vectorization latency changes and chart verified.")
