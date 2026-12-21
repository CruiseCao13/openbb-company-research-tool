"""One forecast per filing. Freeze the input row before attaching any FY+2 amounts."""
from collections import Counter

import numpy as np
import pandas as pd

from research.valuation.model import _read, _forecast, _error
from research.valuation.diagnostics import _paired
from research.panel.checks import digest


def consecutive(issuer, day):
    visible = issuer.loc[issuer.available_from <= day]
    active = visible.loc[visible.censor_from.isna() | (visible.censor_from > day)]
    if active.empty or visible.iloc[-1].accession != active.iloc[-1].accession:
        return active.iloc[:0]
    gaps = active.fiscal_start.sub(active.fiscal_end.shift()).dt.days.ne(1)
    return active.iloc[np.flatnonzero(gaps)[-1]:].tail(3)


def forecast(drivers, out):
    issuers = _read(drivers / "drivers.parquet")
    records, counts = [], Counter()
    for cik, group in issuers.items():
        for i, row in enumerate(group.itertuples()):
            day = row.available_from
            if day.year not in range(2015,2020):
                continue
            if not (row.cfo > row.capex >= 0 and 0 < (day-row.fiscal_end).days < 364):
                counts["invalid_starting_cash_or_clock"] += 1
                continue
            # Same fiscal year cannot be replaced by a stale earlier original.
            h = consecutive(group, day)
            if h.empty or h.iloc[-1].accession != row.accession:
                counts["expired"] += 1
                continue
            r = dict(cik=cik, accession=row.accession, day=day, fiscal_end=row.fiscal_end,
                     forecast_years=2, cash_proxy=row.cfo-row.capex, cash_flat=row.cfo-row.capex,
                     security_id=None, ticker=None, revenue=row.revenue, cfo=row.cfo,
                     capex=row.capex, operating_income=row.operating_income)
            status = _forecast(r, h)
            counts[status] += 1
            if status == "forecast":
                records.append(r)
    forecasts = pd.DataFrame(records)
    forecasts.to_parquet(out / "forecasts.parquet", index=False)
    return dict(counts=dict(counts), issuers=forecasts.cik.nunique(),
                sha256=digest(out/"forecasts.parquet"))


def evaluate(drivers, origin, out):
    import json
    path = origin / "forecasts.parquet"
    if digest(path) != json.loads((origin/"result.json").read_text())["sha256"]:
        raise ValueError("changed cash forecast")
    issuers = _read(drivers/"drivers.parquet")
    forecasts = pd.read_parquet(path)
    rows = [{**r, **_error(r, issuers[r["cik"]])} for r in forecasts.to_dict("records")]
    data = pd.DataFrame(rows)
    data.to_parquet(out/"errors.parquet",index=False)
    paired = data.loc[data.status=="paired"]
    paired[["cik","cash_proxy","cash_forecast","observed_cash","model_scaled_abs",
            "flat_scaled_abs"]].to_csv(out/"cash.csv",index=False)
    result = _paired(paired)
    result["coverage"] = data.status.value_counts().to_dict()
    result["primary_hurdle"] = "UNRESOLVED" if not len(paired) else (
        "FAILED" if result["mean_scaled_gain"] <= 0 else "positive_descriptive_only")
    return result
