"""Read only pinned EXP-001 inputs. All generated files except aggregate results stay private."""

import json
import sys
from hashlib import sha256
from pathlib import Path

import duckdb
import exchange_calendars as xc
import pandas as pd
from research.decision_gate import assess_snapshot
from research.experiments.exp002 import PIN
from research.experiments.first_us_dataset import ASOF, COMPANIES, END, START

from .replay import run
from .valuation import forecast_errors, value
from .vintages import asof, build, history

VALID = "7d6820463a96459f57bbaddea3fd663878edd912adb811985880c38b38a1f274"


def experiment(folder, root):
    def read(name, digest):
        raw = (folder / name).read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError(name)
        return json.loads(raw)

    manifest = read("manifest.json", PIN)

    def load(name):
        return read(name, manifest["sources"][name]["sha256"])

    gate = assess_snapshot(
        read("validation.json", VALID),
        symbols=COMPANIES,
        manifest_sha256=PIN,
        validation_sha256=VALID,
    )
    root.mkdir(parents=True, exist_ok=False)
    calendar = xc.get_calendar("XNAS")
    prices = {}
    for name in COMPANIES:
        f = pd.DataFrame(load(name + "_sdk.json")).set_index("date")
        f.index = pd.to_datetime(f.index)
        if (
            not f.index.equals(calendar.sessions_in_range(START, END))
            or not (f.open > 0).all()
        ):
            raise ValueError("session or open mismatch")
        prices[name] = f
    with duckdb.connect() as db:
        summary = history(db, build(load, root))
        db.sql("select * from versions where prior_amount<>amount").to_csv(
            str(root / "changes.csv")
        )
        model = value(asof(db, ASOF), root)
        model["annual_errors"] = forecast_errors(db)
        study = run(db, prices, calendar, root)
    result = dict(
        protocol="1a9b255",
        decision="NO_ACTION",
        preflight=gate,
        annual=summary,
        msft=model,
        study=study,
        forward_test="not_observed",
    )
    (root / "results.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    experiment(Path(sys.argv[1]), Path(sys.argv[2]))
