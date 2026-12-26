"""Reconstruct dated observations and evaluate fixed feature groups offline."""
from __future__ import annotations

from argparse import ArgumentParser
from collections import Counter
import csv
from hashlib import file_digest
import json
import os
from pathlib import Path
import sys

import numpy as np
import scipy

from examples.evaluate_archive import EQUITIES, MARKET, reconstruct
from research.core.evaluation import expanding_reference
from research.core.feature_study import forecast, market_inputs, summarize

HERE = Path(__file__).resolve().parent
EXPECTED = "15cc00e3a447ed0b33e509ea4a1a16490da8132461d8d902468944280926ce43"


def observed(root, *, prices_only=False):
    manifest = HERE / "sources.json"
    rows, audit, source, days, daily = reconstruct(root, manifest)
    if audit["rows_sha256"] != EXPECTED:
        raise ValueError("baseline_population_mismatch")
    companies = json.loads((HERE/"probability-watchlist.json").read_text())["companies"]
    if set(companies) != {*EQUITIES, MARKET}:
        raise ValueError("universe_mismatch")
    if not prices_only:
        from research.core.fundamentals import features, load_facts

        facts = load_facts(root, json.loads(manifest.read_text()), companies)
    indices = {day: i for i, day in enumerate(days)}
    groups = {"price": [], "matched": []}
    quality = {t: Counter() for t in EQUITIES}
    coverage = {t: Counter() for t in EQUITIES}
    for r in expanding_reference(rows):
        t, day = r["ticker"], r["origin"]
        q = quality[t]
        q["original"] += 1
        if "past_frequency" not in r["references"]:
            q["warmup"] += 1
            continue
        metrics = market_inputs(daily[t], daily[MARKET], indices[day])
        obs = dict(r, **metrics)
        groups["price"].append(obs)
        q["price"] += 1
        if day >= "2020-01-01":
            coverage[t]["eligible_price"] += 1
        if prices_only:
            continue
        price = float(source[t]["stock_prices"][day][0])
        inputs = features(facts, t, day, price)
        if inputs.get("filed") and inputs["filed"] >= day:
            raise ValueError("filing_after_cutoff")
        for col in ["fundamental", "valuation"]:
            if inputs[col] is None:
                q["missing_"+col] += 1
        if inputs["fundamental"] is not None and inputs["valuation"] is not None:
            groups["matched"].append(dict(obs, **inputs))
            q["matched"] += 1
            if day >= "2020-01-01":
                coverage[t]["eligible_matched"] += 1
        elif day >= "2020-01-01":
            coverage[t]["omitted_financials"] += 1
    return groups, dict(baseline_sha256=audit["rows_sha256"], coverage=quality,
                        evaluation_eligibility=coverage,
                        environment=dict(python=sys.version.split()[0], numpy=np.__version__,
                                         scipy=scipy.__version__, calendar=audit["environment"]["exchange_calendars"]))


def export(rows, path):
    with path.open("x", newline="") as fp:
        writer = csv.writer(fp)
        keys = ("origin", "start", "end", "ticker", "realized_return")
        writer.writerow([*keys, "model", "p0", "p1", "p2", "p3"])
        for x in rows:
            for name, probabilities in x["forecasts"].items():
                writer.writerow([*(x[k] for k in keys), name, *probabilities])
    with path.open("rb") as fp:
        return file_digest(fp, "sha256").hexdigest()


def main():
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new private directory outside Git")
    parser.add_argument("--prices-only", action="store_true", help="omit the matched accounting study")
    args = parser.parse_args()
    if not os.environ.get("OPENBB_ARCHIVE"):
        parser.error("set OPENBB_ARCHIVE to the pinned archive directory")
    root = Path(os.environ["OPENBB_ARCHIVE"]).expanduser().resolve(strict=True)
    out = args.out.expanduser().resolve()
    if out.exists() or out.is_relative_to(root) or any((d/".git").exists() for d in out.parents):
        parser.error("choose a new directory outside Git and the archive")
    panels, audit = observed(root, prices_only=args.prices_only)
    out.mkdir(parents=True, mode=0o700)
    report = dict(mode="RETROSPECTIVE_ONLY", audit=audit, panels={})
    for name, rows in panels.items():
        if name == "matched" and args.prices_only:
            continue
        forecasts, folds = forecast(rows, EQUITIES, financials=name == "matched")
        panel = summarize(forecasts, folds)
        panel["sha256"] = export(forecasts, out / (name+".csv"))
        report["panels"][name] = panel
        print(name, panel["status"], len(forecasts), "stock-date observations")
        for key, result in panel.get("models", {}).items():
            print(key, " ".join(f"{k}={v:.6f}" for k, v in result["scores"].items()))
    (out/"diagnostics.json").write_text(json.dumps(report, allow_nan=False, indent=2)+"\n")
    if any(p["status"] != "SUCCESS" for p in report["panels"].values()):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
