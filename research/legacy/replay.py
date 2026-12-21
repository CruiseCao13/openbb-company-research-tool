"""Offline historical decision evidence. No scoring or order generation."""

import json
import pandas as pd
from research.core.activity import activity
from .activity import compare, holdings
from .business import business
from research.core.finance import total_wealth, risk

CUTOFF = "2024-12-31T21:00:00+00:00"

# Fixed sensitivity grid; no winner selection on retrospective data.
RISK_RESERVES = (0.0, 0.10, 0.20, 0.30)


def compare_risk_reserves(frames, out):
    """Reuse the EXP-004 ledger. No change to hard limits or base protocol."""
    from research.experiments.exp004.study import replay
    from research.experiments.exp004.ledger import KEYS, LIMIT

    outcomes = []
    for reserve in RISK_RESERVES:
        path = out / f"reserve_{int(reserve * 100):02d}"
        path.mkdir(parents=True, exist_ok=False)
        result = replay(frames, path, reserve=reserve)
        arms = {}
        for name in ("active", "fixed_capped"):
            model = result["models"][name]
            arms[name] = {
                "net": model["net"],
                "fees": model["fees"],
                "mean_gross": model["mean_gross"],
                "close_drawdown": model["close_drawdown"],
                "post_breaches": model["breach_counts"]["post"],
                "close_updated_breaches": model["breach_counts"]["updated"],
                "close_updated_by_limit": model["by_limit"]["updated"],
            }
        outcomes.append({"reserve": reserve, "days": result["days"], **arms})
    return {
        "scope": "retrospective sensitivity; same previously inspected three-stock panel",
        "hard_limits": dict(zip(KEYS, LIMIT)),
        "selected_reserve": None,
        "continuous_risk_validated": False,
        "execution_allowed": False,
        "outcomes": outcomes,
    }


def screen(company, market, checks, prior, position):
    from research.experiments.exp004.ledger import breaches

    flags = []
    if company["ttm_cash_proxy"] <= 0:
        flags.append("nonpositive_cash_proxy")
    if company["ttm_net_income"] <= 0:
        flags.append("nonpositive_earnings")
    if company["current_ratio"] < 1:
        flags.append("current_liabilities_above_current_assets")
    if company["conversion"] is not None and company["conversion"] < 1:
        flags.append("operating_cash_below_income")
    if market["decline"] and market["high_activity"]:
        flags.append("high_activity_decline_without_validated_edge")
    if checks is None:
        flags.append("missing_external_checks")
    elif (
        checks["matched_within_cent"] != 6
        or not checks["all_ex_dates_and_amounts_match"]
    ):
        flags.append("external_discrepancy")
    if not prior:
        flags.append("insufficient_manager_disclosures")
    if breaches(position):
        flags.append("reference_portfolio_outside_limits")
    return flags


def evaluate(snapshot, external, out, *, review_risk=False):
    from research.experiments.exp004.inputs import inputs
    from research.experiments.exp004.ledger import Window, KEYS, LIMIT, breaches
    from research.experiments.exp004.evidence import corroborate, verify

    frames, gate, load = inputs(snapshot)
    if gate["execution_allowed"] is not False or gate["research_ready"] is not False:
        raise ValueError("offline evidence gate required")
    checks = None
    if external:
        verify(external)
        checks = corroborate(external, frames)
    delayed = holdings(external, CUTOFF)
    paths = pd.DataFrame(
        {s: total_wealth(f, basis="split_adjusted") for s, f in frames.items()}
    )
    trailing = paths.tail(253)
    metrics = risk(trailing, trailing.index)
    portfolio = Window(paths.pct_change(fill_method=None).tail(126).to_numpy()).risk(
        [0.25] * 3
    )
    test, events = compare(frames)
    result = dict(
        scope="retrospective only",
        asof=CUTOFF,
        policy="326f4f4",
        action="NO_ACTION",
        execution_allowed=False,
        preflight=gate,
        external_checks=checks,
        activity_diagnostic=test,
        companies={},
        reference_25pct_each_25pct_cash=dict(zip(KEYS, portfolio)),
        reference_limits=dict(zip(KEYS, LIMIT)),
        reference_breaches=breaches(portfolio),
        alternatives=[
            "retain cash",
            "compare with capped equal basket",
            "obtain new evidence",
        ],
        review_requires=[
            "independent full prices and actions",
            "verified flow and spread data",
            "current personal liquidity and loss limits",
            "out-of-sample advantage after costs",
            "validated controls between rebalances",
        ],
    )
    for s, f in frames.items():
        c = business(s, load, CUTOFF, float(f.close.iloc[-1]))
        m = activity(f, paths[s])
        disclosures = delayed[s]
        delta = (
            disclosures[1]["shares"] - disclosures[0]["shares"]
            if len(disclosures) == 2
            else None
        )
        flags = screen(c, m, checks, delta is not None, portfolio)
        result["companies"][s] = dict(
            business=c,
            activity=m,
            manager=dict(
                name="Vanguard",
                disclosures=disclosures,
                share_change=delta,
                net_cash_flow=None,
                trading_intent=None,
            ),
            trailing_252=metrics["assets"][s],
            personal_safety=dict(
                cash_reserve=None, normal_expenses=None, behavioral_tolerance=None
            ),
            flags=flags,
            blockers=gate["symbols"][s]["blockers"]
            + [
                "unobserved_net_flows",
                "unobserved_execution_depth",
                "personal_limits_unknown",
                "no_validated_edge",
            ],
            action="NO_ACTION",
        )
    result["trailing_252_correlation"] = metrics["correlation"]
    out.mkdir(parents=True, exist_ok=False)
    if review_risk:
        result["risk_reserve_review"] = compare_risk_reserves(frames, out / "risk_review")
    payload = json.dumps(result, allow_nan=False, indent=2) + "\n"
    (out / "decision.json").write_text(payload)
    pd.DataFrame(events).to_csv(out / "activity.csv", index=False)
    return result
