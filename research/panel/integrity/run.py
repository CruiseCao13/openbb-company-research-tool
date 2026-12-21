"""Replay pinned private historical evidence without a provider call."""

from pathlib import Path
import json
import duckdb
import pandas as pd
import numpy as np
from .. import broad, executions, filing_clock, settlements, reconciliation
from ..build import checked
from . import choices, valuation, stability, verify

HERE = Path(__file__).parent


def plain(v):
    if isinstance(v, np.generic):
        return v.item()
    raise TypeError(type(v).__name__)


def save(p, value):
    p.write_text(
        json.dumps(value, indent=2, sort_keys=True, allow_nan=False, default=plain)
        + "\n"
    )


def pack(out):
    # Isolated read model. Leave the original historical snapshot immutable.
    with duckdb.connect(str(out / "integrity.duckdb")) as db:
        for name, file in {
            "candidates": "broad.parquet",
            "filings": "clocks.parquet",
            "filing_windows": "windows.parquet",
            "settlements": "settlements.parquet",
            "quote_quality": "quality/daily.parquet",
            "total_return_audit": "quality/monthly.parquet",
            "executions": "venue/issuer_executions.parquet",
            "equity_scenarios": "valuation.parquet",
            "paired_predictions": "paired_h5.parquet",
        }.items():
            db.read_parquet(str(out / file)).create(name)
        db.read_csv(str(out / "action_evaluation.csv")).create("actions")
        db.read_csv(str(out / "valuation_gate.csv"), all_varchar=True).create(
            "valuation_gate"
        )
        db.execute("checkpoint")


def run(snapshot, out):
    base = snapshot / "verified.duckdb"
    old = snapshot / "v1"
    if out.exists() or out.resolve().is_relative_to(snapshot.resolve()):
        raise ValueError("use a separate new output folder")
    pins = json.loads((HERE / "inputs.json").read_text())
    for name, digest in pins.items():
        checked(snapshot / name, digest)
    out.mkdir(parents=True)
    review = reconciliation.run(base, out / "quality")
    sec = snapshot / "sec"
    exit_stats = settlements.audit(
        base,
        HERE.parent / "settlement_sources.csv",
        sec / "settlements",
        out / "settlements.parquet",
        out / "settlements.json",
    )
    x = pd.read_parquet(old / "issuer_months.parquet")
    forecasts = pd.read_parquet(old / "H5_forecasts.parquet")
    log = pd.read_csv(old / "decision_log.csv", parse_dates=["day"])
    with duckdb.connect(str(base), read_only=True, config={"threads": 2}) as db:
        group, universe = broad.build(db, snapshot / "quarter/marks.parquet")
        group.to_parquet(out / "broad.parquet", index=False)
        save(out / "broad.json", universe)
        clocks, windows, time = filing_clock.replay(db, sec / "filings.zip")
        clocks.to_parquet(out / "clocks.parquet", index=False)
        windows.to_parquet(out / "windows.parquet", index=False)
        values = valuation.run(db, x, pd.read_parquet(sec / "facts.parquet"), out)
        h5 = stability.run(db, forecasts, out / "quality/daily.parquet", x, out)
        actions = choices.run(db, log, forecasts, x, out)
    venue = executions.run(snapshot / "edga", old, out / "venue")
    cross = verify.check_valuation(pd.read_parquet(out / "valuation.parquet"))
    cross["venue_cells"] = verify.check_spreads(
        snapshot / "edga", out / "venue/issuer_executions.parquet", venue
    )
    report = dict(
        action="NO_ACTION",
        execution_allowed=False,
        scope="exploratory retrospective checks",
        confirmed_independent_pair=False,
        permanent_ids=False,
        real_portfolio_fills=False,
        input_count=len(pins),
        observed_trading_costs=venue,
        disclosure_clock=time,
        settlements=exit_stats,
        price_review=review["counts"],
        universe=universe["all"],
        share_basis_proxy={k: v["issuer_ciks"] for k, v in universe["by_size"].items()},
        cash_flow=values,
        h5=h5,
        actions=actions,
        independent_checks=cross,
    )
    save(out / "summary.json", report)
    pack(out)
    print(report["action"], cross)
    return 0
