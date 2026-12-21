"""Offline, dated 10-K forecast and valuation. Only errors.parquet sees outcomes."""

import hashlib
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from research.panel.build import checked
from research.panel.integrity.valuation import check
from research.panel.integrity.valuation_inputs import candidates

from .pricing import DRAWS, PATHS, SEED, capital, market, prices

KEY = ["security_id", "day", "cik", "accession", "ticker"]
FIELDS = ["revenue", "operating_income", "cfo", "capex", "interest", "tax",
          "pretax", "gross_debt", "net_borrowing", "cash", "shares"]
NUMERIC = ["growth", "cash_forecast", "equity_cost", "wacc", *PATHS]
for _path in PATHS:
    NUMERIC += ["implied_growth_" + _path, _path + "_per_share",
                _path + "_p05", _path + "_p50", _path + "_p95"]
STOP = pd.Timestamp("2022-01-01")


def _read(drivers):
    data = pd.read_parquet(drivers)
    if data.duplicated(["cik", "accession"]).any() or data.duplicated(["cik", "fiscal_end"]).any():
        raise ValueError("ambiguous 10-K history")
    if not (
        data.form.eq("10-K") & data.fiscal_end.lt(STOP) & data.available_from.lt(STOP)
        & data.fiscal_end.le(data.filed) & data.fiscal_end.le(data.accepted)
        & data.filed.lt(data.available_from) & data.accepted.lt(data.available_from)
        & (data.censor_from.isna() | data.censor_from.gt(data.available_from))
        & (data.fiscal_end - data.fiscal_start).dt.days.between(363, 370)
    ).all():
        raise ValueError("invalid original disclosure window")
    for name in FIELDS:
        valid = data[name + "_status"].isin(["reported", "derived"])
        data[name] = data[name].astype(float).where(valid & np.isfinite(data[name]))
    return {k: g.sort_values("fiscal_end") for k, g in data.groupby("cik")}


def _history(row, issuer, doc):
    if issuer is None:
        return "no_drivers", None
    released = issuer.loc[issuer.available_from.le(row.day)]
    if released.empty or released.iloc[-1].accession != row.accession:
        return "stale_or_unavailable_original", None
    seen = released.loc[released.censor_from.isna() | released.censor_from.gt(row.day)]
    if seen.empty or seen.iloc[-1].accession != row.accession:
        return "stale_or_unavailable_original", None
    cur = seen.iloc[-1]
    if (cur.fiscal_end != doc["year_end"] or cur.filed != row.filed
            or (cur.cfo, cur.capex, cur.shares) != (row.cfo, row.capex, row.shares)):
        return "driver_mismatch", None
    if not 0 < (row.day - cur.fiscal_end).days < 364:
        return "forecast_horizon_changed", None
    if (not np.isfinite([cur.shares, cur.cfo, cur.capex, row.archive_close,
                         cur.shares * row.archive_close, cur.cfo - cur.capex]).all()
            or min(cur.shares, row.archive_close, cur.cfo - cur.capex) <= 0
            or cur.capex < 0):
        return "invalid_origin", None
    # Do not join across missing reports, fiscal-year changes or amendment cuts.
    gaps = seen.fiscal_start.sub(seen.fiscal_end.shift()).dt.days.ne(1)
    return "accepted", seen.iloc[np.flatnonzero(gaps)[-1]:].tail(3)


def _forecast(r, history):
    """FY+2 profit and cash bridge from up to three consecutive reports."""
    if len(history) < 2 or not history.revenue.gt(0).all():
        return "revenue_history_unavailable"
    g = float(history.revenue.pct_change(fill_method=None).iloc[1:].median())
    if not np.isfinite(g):
        return "invalid_revenue_growth"
    r.update(raw_revenue_growth=g, growth=float(np.clip(g, -.10, .15)))
    if history[["operating_income", "cfo", "capex"]].isna().any().any() or (history.capex < 0).any():
        return "incomplete_operating_history"
    margin = (history.operating_income / history.revenue).median()
    conversion = ((history.cfo - history.operating_income) / history.revenue).median()
    intensity = (history.capex / history.revenue).median()
    sales = r["revenue"] * (1 + r["growth"]) ** r["forecast_years"]
    earnings = sales * margin
    cfo = earnings + sales * conversion
    capex = sales * intensity
    if not np.isfinite([sales, earnings, cfo, capex, cfo - capex]).all():
        return "forecast_out_of_domain"
    r.update(median_operating_margin=margin, median_cash_conversion_gap=conversion,
             median_capex_intensity=intensity, revenue_forecast=sales,
             operating_income_forecast=earnings, cfo_forecast=cfo,
             capex_forecast=capex, cash_forecast=cfo - capex)
    return "forecast"


def _estimate(db, row, history, shocks):
    cur = history.iloc[-1]
    key = {k: getattr(row, k) for k in KEY}
    r = dict.fromkeys(NUMERIC)
    r.update(key, fiscal_end=cur.fiscal_end, available_from=cur.available_from,
             accepted=cur.accepted, filed=cur.filed, price=row.archive_close,
             share_count=cur.shares, market_cap=cur.shares * row.archive_close,
             cash_proxy=cur.cfo - cur.capex, cash_flat=cur.cfo - cur.capex,
             forecast_years=2, history_accessions=list(history.accession),
             action="NO_ACTION", execution_allowed=False)
    for field in FIELDS:
        r[field] = None if pd.isna(cur[field]) else float(cur[field])
        r[field + "_status"] = cur[field + "_status"]
        r[field + "_tag"] = cur[field + "_tag"]
    r["forecast_status"] = _forecast(r, history)
    r.update(market(db, row))
    prior = history.gross_debt.shift().iloc[-1]
    r["capital_status"] = capital(r, None if pd.isna(prior) else float(prior))
    scenarios = []
    priced = []
    for name in PATHS:
        state, cases = prices(r, name, shocks)
        r[name + "_status"] = state
        if state == "priced":
            priced.append(name)
        scenarios.extend({**key, **case} for case in cases)
    r["status"] = ("both" if len(priced) == 2 else
                   priced[0] + "_only" if priced else "unpriced")
    return r, scenarios


def _error(r, issuer):
    """Evaluate the first original for the full fiscal year after FY+1."""
    result = {k: r[k] for k in KEY}
    if r["cash_forecast"] is None:
        return dict(**result, status="no_forecast")
    # FY+1 has partly elapsed at disclosure. Never substitute it for FY+2.
    target = issuer.loc[(issuer.fiscal_start - r["fiscal_end"]).dt.days.between(365, 372)]
    if len(target) != 1:
        return dict(**result, status="missing_or_ambiguous_full_year")
    t = target.iloc[0]
    if not r["day"] < t.fiscal_start <= t.fiscal_end < t.available_from < STOP:
        return dict(**result, status="ineligible_target_clock")
    result.update(target_accession=t.accession, target_start=t.fiscal_start,
                  target_end=t.fiscal_end, target_available_from=t.available_from)
    # Report failed inputs independently. When CFO is missing, revenue can
    # still have a paired error. Dollar errors and margin points stay separate.
    for field in ("revenue", "operating_income", "cfo", "capex"):
        observed = t[field]
        if np.isfinite(observed) and (field != "capex" or observed >= 0):
            result[field + "_observed_usd"] = observed
            result[field + "_model_error_usd"] = r[field + "_forecast"] - observed
            result[field + "_flat_error_usd"] = r[field] - observed
    if t.revenue > 0 and np.isfinite(t.operating_income):
        observed_margin = t.operating_income / t.revenue
        result["margin_model_error"] = r["median_operating_margin"] - observed_margin
        result["margin_flat_error"] = r["operating_income"] / r["revenue"] - observed_margin
    if not np.isfinite([t.cfo, t.capex, t.cfo - t.capex]).all() or t.capex < 0:
        return dict(**result, status="incomplete_target")
    actual = t.cfo - t.capex
    result["observed_cash"] = actual
    for method, prediction in [("model", r["cash_forecast"]), ("flat", r["cash_flat"])]:
        error = prediction - actual
        scaled = abs(error) / r["cash_proxy"]
        if not np.isfinite([error, scaled]).all():
            return {**{k: r[k] for k in KEY}, "status": "invalid_error"}
        result.update({method + "_error_usd": error, method + "_scaled_abs": scaled})
    return dict(**result, status="paired")


def _driver_errors(errors):
    results = {}
    for field in ("revenue", "operating_income", "cfo", "capex", "margin"):
        unit = "" if field == "margin" else "_usd"
        keys = [field + "_" + method + "_error" + unit for method in ("model", "flat")]
        pairs = [[abs(row[k]) for k in keys] for row in errors if all(k in row for k in keys)]
        model, flat = np.mean(pairs, axis=0).tolist() if pairs else (None, None)
        results[field] = dict(pairs=len(pairs), unit="USD" if unit else "fraction",
                              model_mae=model, flat_mae=flat)
    return results


def evaluate(snapshot, drivers, out):
    """Consume a pinned private snapshot and drivers.parquet, write a fresh directory."""
    snapshot, drivers, out = map(Path, (snapshot, drivers, out))
    if out.exists() or out.resolve().is_relative_to(snapshot.resolve()):
        raise ValueError("use a fresh directory outside the snapshot")
    pins = json.loads((Path(__file__).parents[1] / "panel/integrity/inputs.json").read_text())
    inputs = {}
    for name in ["verified.duckdb", "v1/issuer_months.parquet", "sec/facts.parquet"]:
        checked(snapshot / name, pins[name])
        inputs[name] = pins[name]
    with drivers.open("rb") as stream:
        inputs["drivers.parquet"] = hashlib.file_digest(stream, "sha256").hexdigest()
    issuers = _read(drivers)
    facts = pd.read_parquet(snapshot / "sec/facts.parquet")
    for key in ("start", "end", "filed"):
        facts[key] = pd.to_datetime(facts[key])
    groups = {key: f for key, f in facts.groupby("accession")}
    estimates, scenarios, excluded = [], [], []
    shocks = np.random.default_rng(SEED).triangular(-1., 0., 1., DRAWS)
    with duckdb.connect(str(snapshot / "verified.duckdb"), read_only=True) as db:
        rows = candidates(db, pd.read_parquet(snapshot / "v1/issuer_months.parquet"))
        for row in rows.loc[rows.day.lt(STOP)].itertuples():
            reason, doc = check(row, groups.get(row.accession))
            history = None
            if doc is not None:
                reason, history = _history(row, issuers.get(row.cik), doc)
            if history is None:
                excluded.append({**{k: getattr(row, k) for k in KEY}, "reason": reason})
                continue
            estimate, cases = _estimate(db, row, history, shocks)
            estimates.append(estimate)
            scenarios.extend(cases)

    # Resolve outcomes only after all estimates have been fixed.
    errors = [_error(r, issuers[r["cik"]]) for r in estimates]
    pairs = [e for e in errors if e["status"] == "paired"]
    panel = pd.DataFrame(estimates) if estimates else pd.DataFrame(columns=[
        *KEY, *NUMERIC, "fiscal_end", "available_from", "price", "market_cap",
        "share_count", "cash_proxy", "cash_flat", "forecast_years",
        "status", "action", "execution_allowed", "fcff_status", "fcfe_status",
    ])
    out.mkdir(parents=True)
    panel.to_parquet(out / "estimates.parquet", index=False)
    for name, rows, extra in [("scenarios", scenarios, ["path", "scenario", "status"]),
                              ("exclusions", excluded, ["reason"]), ("errors", errors, ["status"])]:
        table = pd.DataFrame(rows) if rows else pd.DataFrame(columns=KEY + extra)
        table.to_parquet(out / (name + ".parquet"), index=False)
    return dict(
        policy="annual-valuation-v1", inputs_sha256=inputs, action="NO_ACTION",
        execution_allowed=False, origins=len(estimates), issuers=int(panel.cik.nunique()),
        exclusions=len(excluded), status=panel.status.value_counts().to_dict(),
        paired_cash_forecasts=len(pairs), driver_errors=_driver_errors(errors),
        model_mae_over_start_cash=float(np.mean([p["model_scaled_abs"] for p in pairs])) if pairs else None,
        flat_mae_over_start_cash=float(np.mean([p["flat_scaled_abs"] for p in pairs])) if pairs else None,
        model_lower_error_count=sum(int(p["model_scaled_abs"] < p["flat_scaled_abs"]) for p in pairs),
        seed=SEED, draws=DRAWS,
        limitations=["retrospective_selected_positive_cash_subset", "archival_price_scale_filter",
                     "unverified_adjusted_return_lineage", "assumed_premium_and_terminal_growth",
                     "no_independent_forward_evidence", "scenario_quantiles_are_not_probabilities"],
    )
