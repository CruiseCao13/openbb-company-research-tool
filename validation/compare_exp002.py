"""Require the complete cross-language key set and compare numeric values."""
import csv
import json
from pathlib import Path
import sys
import math

folder = Path(sys.argv[1])
result = json.loads((folder / "results.json").read_text())
expected = {f"{s}.{k}": v for s, d in result["assets"].items()
            for k, v in d.items() if k != "quantiles"}
for matrix in ["annual_covariance", "correlation"]:
    expected.update({f"{matrix}.{i}.{j}": v for i, d in result[matrix].items() for j, v in d.items()})
expected["central_ev"] = result["msft"]["scenarios"]["central"]["ev"]
expected.update(zip(["p05", "p50", "p95"], result["msft"]["simulated_ev_p05_p50_p95"]))
with (folder / "reference.csv").open() as f:
    rows = list(csv.DictReader(f))
ref = {row["key"]: float(row["value"]) for row in rows}
if len(rows) != len(expected) or ref.keys() != expected.keys():
    raise ValueError("reference key mismatch")
for key, v in expected.items():
    if not math.isfinite(ref[key]) or not math.isclose(v, ref[key], abs_tol=1e-12, rel_tol=1e-10):
        raise ValueError(key)
print(len(ref), "matched; max absolute difference / max(1, abs(reference)):",
      max(abs(expected[k]-v)/max(1, abs(v)) for k, v in ref.items()))
