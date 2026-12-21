"""Run from repo root with python -m research.experiments.exp002 SNAPSHOT NEW_DIRECTORY."""
import json
import sys
from hashlib import sha256
from pathlib import Path
from importlib.metadata import version

import duckdb
import numpy as np
import pandas as pd
import exchange_calendars as xc
from research.finance import risk, total_wealth, scenarios, veto, tail_loss
from research.experiments.momentum_probe import probe
from research.experiments.first_us_dataset import filings_before, COMPANIES, ASOF, START, END
from research.decision_gate import assess_snapshot

PIN = "6162b042cf27843370d80a8e05ce84ebe22293bf355431098337ccbc52874d57"
METRICS = ["NetCashProvidedByUsedInOperatingActivities", "PaymentsToAcquirePropertyPlantAndEquipment",
           "InterestExpense", "IncomeTaxExpenseBenefit",
           "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"]


def msft(load, out):
    cik = COMPANIES["MSFT"]
    filings = filings_before(load("MSFT_sec_submissions.json"), cik)
    company = load("MSFT_sec_companyfacts.json")
    if str(company["cik"]).zfill(10) != cik:
        raise ValueError("CIK mismatch")
    rows = []
    for metric in METRICS:
        for fact in company["facts"]["us-gaap"][metric]["units"]["USD"]:
            f = filings.get(fact["accn"])
            if (f and f["filing_date"] == fact["filed"] and f["form"] == fact["form"]
                    and fact.get("start") == "2023-07-01" and fact["end"] == "2024-06-30"):
                rows.append(dict(metric=metric, usd=fact["val"], accepted=f["available_at"],
                                 accession=fact["accn"], period_end=fact["end"], filed=fact["filed"]))
    facts = pd.DataFrame(rows)
    facts.to_parquet(out / "facts.parquet", index=False)
    with duckdb.connect() as db:
        db.read_parquet(str(out / "facts.parquet")).create_view("facts")
        selected = db.execute("""
          SELECT metric, usd, accepted FROM facts
          WHERE CAST(accepted AS TIMESTAMPTZ) <= ? AND accession = ?
        """, [ASOF, "0000950170-24-087843"]).df()
    if set(selected.metric) != set(METRICS) or len(selected) != 5:
        raise ValueError("missing or ambiguous fiscal-year facts")
    values = selected.set_index("metric").usd.to_dict()
    cfo, capex, interest, tax, pretax = [values[k] for k in METRICS]
    effective = tax / pretax
    cash = cfo - capex + interest * (1 - effective)
    model, draws = scenarios(cash, effective)
    draws.to_csv(out / "draws.csv", index=False)
    return dict(inputs_usd=values, effective_tax=effective, fcff_proxy=cash,
                accepted=selected.accepted.iloc[0], **model)


def run(folder, out):
    raw = (folder / "manifest.json").read_bytes()
    if sha256(raw).hexdigest() != PIN:
        raise ValueError("original EXP-001 required")
    manifest = json.loads(raw)

    def load(name):
        content = (folder / name).read_bytes()
        if sha256(content).hexdigest() != manifest["sources"][name]["sha256"]:
            raise ValueError(name)
        return json.loads(content)

    validation = (folder / "validation.json").read_bytes()
    digest = sha256(validation).hexdigest()
    if digest != "7d6820463a96459f57bbaddea3fd663878edd912adb811985880c38b38a1f274":
        raise ValueError("validation mismatch")
    gate = assess_snapshot(json.loads(validation), symbols=COMPANIES,
                           manifest_sha256=PIN, validation_sha256=digest)
    sessions = xc.get_calendar("XNAS").sessions_in_range(START, END)
    wealth, checks = {}, {}
    out.mkdir(parents=True, exist_ok=False)
    for symbol in COMPANIES:
        f = pd.DataFrame(load(symbol + "_sdk.json")).set_index("date")
        f.index = pd.to_datetime(f.index)
        if not f.index.equals(sessions):
            raise ValueError("session mismatch")
        w = total_wealth(f, basis="split_adjusted")
        wealth[symbol] = w
        f.to_csv(out / (symbol + ".csv"))
        gap = (w.pct_change() - f.adjusted_close.pct_change(fill_method=None)).iloc[1:]
        if not np.isfinite(gap).all():
            raise ValueError("invalid vendor adjusted close")
        checks[symbol] = dict(max_daily_difference_bp=float(gap.abs().max() * 10000),
                              date=str(gap.abs().idxmax().date()), dividends=int((f.dividend > 0).sum()),
                              splits=int((f.split_ratio > 0).sum()),
                              price_return=float(f.close.iloc[-1]/f.close.iloc[0]-1))
    paths = pd.DataFrame(wealth)
    report = risk(paths, sessions)
    report["exploratory_forecasts"] = {s: probe(paths[s]) for s in COMPANIES}
    weights = [.25] * 3
    # Daily reset, 25% cash, no costs. Stress illustration only.
    daily = paths.pct_change().iloc[1:] @ weights
    _, es = tail_loss(daily)
    report.update(manifest=PIN, versions={p: version(p) for p in
                  ["numpy", "pandas", "duckdb", "pyarrow", "exchange-calendars", "statsmodels", "scipy", "pydantic"]},
                  same_vendor_diagnostics=checks, msft=msft(load, out), portfolio_es95=es,
                  stress_return=float(np.dot(weights, [-.20, -.20, -.40])),
                  preflight=gate, risk_screen=veto(weights, es, evidence=gate["research_ready"],
                                                   model=False, liquidity=None, opportunity=None))
    (out / "results.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
