"""Compare four separate binary events over five horizons on a frozen 13F roster."""
from argparse import ArgumentParser
from hashlib import file_digest
import json
import os
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import sklearn

from examples.horizon_panel import HORIZONS, extract
from research.core.horizons import forecast, recalibration, summarize, tasks


def study(root, out, *, exclude_splits=False):
    root, out = root.resolve(strict=True), out.resolve()
    if out.exists() or out.is_relative_to(root) or any((p/".git").exists() for p in out.parents):
        raise ValueError("use a new private directory outside the checkout and the archive")
    out.mkdir(mode=0o700, parents=True)
    days, market, panel, audit = extract(root, out, exclude_splits=exclude_splits)
    report = dict(mode="RETROSPECTIVE_ONLY", status="COMPUTED", quality="PARTIAL",
                  reference="ANNUAL_TRAINING_FREQUENCY", exclude_splits=exclude_splits,
                  versions=dict(sklearn=sklearn.__version__, pandas=pd.__version__,
                                numpy=np.__version__, duckdb=duckdb.__version__),
                  audit=audit, horizons={})
    with duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}) as db:
        for h in HORIZONS:
            folds, predictions = {}, []
            for index in (True, False):
                rows = tasks(panel, market, h, days, index=index)
                pred, log = forecast(rows, h, index=index)
                folds["market" if index else "stocks"] = log
                predictions.append(pred)
            results = pd.concat(predictions, ignore_index=True)
            file = out/f"predictions-{h}.parquet"
            db.from_df(results).write_parquet(str(file))
            metrics = summarize(results, h)
            if h == 21:
                roster = pd.read_csv(out/"roster.csv", dtype=str, keep_default_na=False)
                report["calibration"] = recalibration(results, roster.set_index("ticker").cik)
            report["horizons"][h] = dict(folds=folds, metrics=metrics)
            print(h, "sessions", {name: round(info["comparisons"]["full"]["skill"], 5)
                                  for name, info in metrics.items()}, flush=True)
    report["digests"] = {}
    for path in sorted(out.iterdir()):
        with path.open("rb") as stream:
            report["digests"][path.name] = file_digest(stream, "sha256").hexdigest()
    (out/"summary.json").write_text(json.dumps(report, allow_nan=False, indent=2)+"\n")


def main():
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--exclude-splits", action="store_true",
                        help="repeat after quarantining all recorded equity splits")
    args = parser.parse_args()
    if not os.environ.get("OPENBB_ARCHIVE"):
        parser.error("set OPENBB_ARCHIVE to the local pinned archive directory")
    study(Path(os.environ["OPENBB_ARCHIVE"]).expanduser(), args.out.expanduser(),
          exclude_splits=args.exclude_splits)


if __name__ == "__main__":
    main()
