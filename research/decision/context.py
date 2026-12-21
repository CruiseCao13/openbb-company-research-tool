"""Read only origin evidence for a review. Keep labels out of the issuer lookup."""

import json
from math import isclose, isfinite
from pathlib import Path

import pandas as pd

from research.panel.build import checked
from research.panel.checks import digest
from research.statistics import attach_valuations, evaluate

from .review import Case

KEYS = ["security_id", "day", "cik", "accession"]
DRIVERS = [
    "revenue",
    "operating_income",
    "cfo",
    "capex",
    "cash",
    "gross_debt",
    "net_borrowing",
]
VALUE_FIELDS = [
    "price",
    "growth",
    "wacc",
    "equity_cost",
    "fcff",
    "fcfe",
    "cash_forecast",
] + [
    key
    for path in ("fcff", "fcfe")
    for key in (
        path + "_per_share",
        path + "_p05",
        path + "_p50",
        path + "_p95",
        "implied_growth_" + path,
    )
]


def _number(v):
    return None if pd.isna(v) or not isfinite(float(v)) else float(v)


def linked_quote(quality, issue, day):
    """DuckDB DATE columns round-trip through Arrow as datetime.date."""
    block = quality.loc[quality.security_id.eq(issue)]
    dates = pd.to_datetime(block.date, errors="raise")
    hit = block.loc[dates.eq(pd.Timestamp(day))]
    return len(hit) == 1 and hit.linked_adjusted_day.fillna(False).eq(True).all()


def _stats(bundle, case, estimates, load, auxiliary):
    # Inputs must be dated, quality-screened and specific to the predeclared
    # study universe. No quarterly proxy replaces an unavailable monthly series.
    file = bundle / "panel.parquet"
    ledger = bundle / "matched.parquet"
    frame = load(file) if file.is_file() else None
    matched = load(ledger) if ledger.is_file() else None
    if frame is None and matched is None:
        auxiliary.append("dated_study_inputs_unavailable")
        return None
    if frame is not None:
        # H4 may only come from the valuation module's dated estimates.
        frame = frame.drop(
            columns=["available_from", "price", "status", "fcff_per_share"],
            errors="ignore",
        )
        if estimates is not None:
            frame = attach_valuations(frame, estimates)
    study = evaluate(
        frame,
        matched=matched,
        as_of=case.observed_on,
        model="both",
        cost_bps=case.one_way_bps,
    )
    for key, item in study["results"].items():
        if item["status"] != "retrospective_only":
            auxiliary.append(f"{key}:{item['status']}")
        if item["finding"] != "proxy_for_further_validation_only":
            auxiliary.append(f"{key}:{item['finding']}")
        if key != "H6":
            for label in ("forecast", "event_diagnostic"):
                paired = item.get(label, {}).get("monthly_error_reduction", {})
                if paired.get("ci95", [0])[0] <= 0:
                    auxiliary.append(f"{key}:{label}:increment_uncertain")
    return study


def _values(case, estimate, fundamentals, evidence):
    blockers = evidence["blockers"]
    available = [
        s for s in ("fcff", "fcfe") if estimate.status in ("both", s + "_only")
    ]
    if not available or not isclose(float(estimate.price), case.price, rel_tol=1e-9):
        blockers.append("unpriced_or_inconsistent_price")
        return
    if any(_number(estimate.get(k)) != fundamentals[k] for k in DRIVERS):
        blockers.append("valuation_fundamentals_mismatch")
        return
    values = {k: _number(estimate.get(k)) for k in VALUE_FIELDS}
    evidence["conditional_valuation"] = values
    valid = []
    for path in available:
        low, mid, high = (values[path + suffix] for suffix in ("_p05", "_p50", "_p95"))
        if None in (low, mid, high) or not low <= mid <= high:
            evidence["auxiliary"].append(path + "_interval_missing")
            continue
        valid.append(path)
        if case.price < low:
            evidence["for_ownership"].append(path + "_price_below_assumed_interval")
        elif case.price > high:
            evidence["against_ownership"].append(path + "_price_above_assumed_interval")
        else:
            evidence["auxiliary"].append(path + "_price_inside_assumed_interval")
        implied, g = values["implied_growth_" + path], values["growth"]
        if implied is not None and g is not None and implied > g:
            evidence["against_ownership"].append(
                path + "_required_growth_above_assumption"
            )
    evidence["bounded_paths"] = valid
    if not valid:
        blockers.append("no_bounded_valuation")
    if len(valid) != 2:
        evidence["auxiliary"].append("incomplete_capital_bridge")
    if not any(
        s.endswith("_price_below_assumed_interval") for s in evidence["for_ownership"]
    ):
        blockers.append("no_scenario_margin_of_safety")


def assemble(case: Case, bundle: Path, data: Path, snapshot: Path | None):
    day = pd.Timestamp(case.observed_on)
    if day >= pd.Timestamp("2022-01-01"):
        raise ValueError("outside retrospective research cutoff")
    blockers = [
        "unverified_data_lineage",
        "assumed_scenarios_and_costs",
        "incomplete_exit_history",
    ]
    evidence = {
        "issue": case.issue,
        "cik": case.cik,
        "accession": case.accession,
        "observed_on": case.observed_on,
        "price": case.price,
        "blockers": blockers,
        "for_ownership": [],
        "against_ownership": [],
        "auxiliary": [],
        "source_sha256": {},
        "current_conditions": case.market_condition,
    }

    def load(path, columns=None):
        fingerprint = digest(path)
        if path.is_relative_to(data):
            key = str(path.relative_to(data))
            pins = json.loads(
                (Path(__file__).parents[1] / "data/coverage/catalog.json").read_text()
            )
            if key in pins["inputs"] and fingerprint != pins["inputs"][key]:
                raise ValueError("data release mismatch")
        evidence["source_sha256"][path.name] = fingerprint
        return pd.read_parquet(path, columns=columns)

    if case.issue.startswith("spell:"):
        if snapshot is None:
            raise ValueError(
                "historical identity requires the earlier private snapshot"
            )
        file = "v1/issuer_months.parquet"
        pins = json.loads(
            (Path(__file__).parents[1] / "panel/integrity/inputs.json").read_text()
        )
        checked(snapshot / file, pins[file])
        cols = [
            "archive_close",
            "activity",
            "manager_delta",
            "impact",
            "vol",
            "available_after",
            "fcf_proxy",
            "equity",
            "net_income",
            "assets",
        ]
        origins = load(snapshot / file, KEYS + cols)
        quality = load(
            data / "quality/daily.parquet",
            ["security_id", "date", "linked_adjusted_day"],
        )
        if not linked_quote(quality, case.issue, day):
            blockers.append("dated_market_identity_or_quote_unresolved")
    else:
        cols = [
            "candidate_id",
            "first_session",
            "cik",
            "accession",
            "linked",
            "prior_complete",
            "annual_replaced",
            "available_after",
            "prior_activity",
            "prior_volatility",
            "prior_impact",
            "manager_shares",
            "fcf_proxy",
            "equity",
            "net_income",
            "assets",
        ]
        origins = load(data / "cohort/quarters.parquet", cols).rename(
            columns={"candidate_id": "security_id", "first_session": "day"}
        )
        origins = origins[
            origins.linked & origins.prior_complete & ~origins.annual_replaced
        ]
        blockers.extend(["provisional_class_link", "no_verified_anchor_price"])
    origin = origins[(origins.security_id == case.issue) & (origins.day == day)]
    trusted_key = (
        len(origin) == 1
        and origin.iloc[0].cik == case.cik
        and origin.iloc[0].accession == case.accession
        and origin.iloc[0].available_after < day
    )
    if not trusted_key:
        blockers.append("missing_ambiguous_or_expired_issuer")
    else:
        row = origin.iloc[0]
        facts = evidence["historical_context"] = {
            k: _number(row[k])
            for k in cols
            if k
            not in {
                "candidate_id",
                "first_session",
                "cik",
                "accession",
                "linked",
                "prior_complete",
                "annual_replaced",
                "available_after",
            }
        }
        if "archive_close" in facts and not isclose(
            facts["archive_close"] or 0.0, case.price, rel_tol=1e-9
        ):
            blockers.append("market_price_conflict")
            trusted_key = False
        if facts.get("prior_impact", facts.get("impact")) is None:
            blockers.append("missing_historical_liquidity")
        for k in ("fcf_proxy", "equity", "net_income"):
            if facts[k] is None:
                blockers.append("missing_" + k)
            elif facts[k] < 0:
                evidence["against_ownership"].append("negative_" + k)
            elif k == "fcf_proxy" and facts[k] > 0:
                evidence["for_ownership"].append("positive_historical_cfo_less_capex")

    estimates_path = bundle / "estimates.parquet"
    estimates = load(estimates_path) if estimates_path.is_file() else None
    d = load(data / "drivers/drivers.parquet")
    visible = d[(d.cik == case.cik) & (d.available_from <= day)]
    # Do not resurrect an older original after a newer original expires.
    latest = visible[visible.fiscal_end == visible.fiscal_end.max()]
    latest = latest[
        (latest.accession == case.accession)
        & (latest.censor_from.isna() | (latest.censor_from > day))
    ]
    if not trusted_key or len(latest) != 1:
        blockers.append("no_current_driver_match")
    else:
        filing = latest.iloc[0]
        f = evidence["fundamentals_usd"] = {
            k: _number(filing[k])
            if filing[k + "_status"] in ("reported", "derived")
            else None
            for k in DRIVERS
        }
        evidence["filing_available_from"] = str(filing.available_from.date())
        if estimates is not None:
            rows = estimates[
                (estimates.security_id == case.issue)
                & (estimates.day == day)
                & (estimates.cik == case.cik)
                & (estimates.accession == case.accession)
            ]
            if len(rows) == 1 and rows.iloc[0].available_from == filing.available_from:
                _values(case, rows.iloc[0], f, evidence)
    if "conditional_valuation" not in evidence:
        blockers.append("dated_valuation_missing")
    evidence["statistics"] = _stats(
        bundle, case, estimates, load, evidence["auxiliary"]
    )
    return evidence
