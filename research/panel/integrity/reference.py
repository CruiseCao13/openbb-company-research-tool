"""Send only public H5 diagnostics to the R comparison."""

import csv
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    folder = Path(__file__).with_name("evidence")
    stats = json.loads((folder / "summary.json").read_text())["h5"]
    with (folder / "mse_monthly.csv").open() as f:
        keys = sorted(set(r["group_name"] for r in csv.DictReader(f)))
    w = csv.writer(sys.stdout)
    w.writerow(["name", "n", "months", "gain", "delta", "lo", "hi", "p"])
    for k in keys:
        v = stats[k]
        w.writerow(
            [
                k,
                v["rows"],
                v["months"],
                v["relative_mse_gain"],
                v["monthly_delta"],
                *v["ci95"],
                v["p"],
            ]
        )
