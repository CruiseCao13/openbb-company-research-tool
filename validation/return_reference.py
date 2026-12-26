"""Shared test adapter to the independent base-R implementation."""
import csv
from io import StringIO
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def r_reference(data):
    binary = shutil.which("Rscript")
    if not binary:
        raise RuntimeError("base R unavailable")
    buf = StringIO()
    writer = csv.DictWriter(buf, fieldnames=["date", "close", "dividend", "split_ratio"])
    writer.writeheader()
    writer.writerows(data["observations"])
    args = [str(data[k]) for k in ("periods_per_year", "annual_rf", "annual_target", "confidence")]
    output = subprocess.run([binary, "--vanilla", str(ROOT / "validation/return_risk.R"), *args],
                            input=buf.getvalue(), capture_output=True, text=True, check=True, timeout=30)
    return {k: float(v) for k, v in (row.split() for row in output.stdout.splitlines())}
