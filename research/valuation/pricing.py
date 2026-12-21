"""Separate firm and equity paths. Scenario shocks describe assumptions only."""

import numpy as np
from scipy.stats import linregress

from research.core.business import implied_growth
from research.core.finance import dcf, wacc
from research.experiments.exp003.valuation import bridge

SEED = 7401
DRAWS = 4096
PREMIUM = 0.05
TERMINAL = 0.02
PATHS = ("fcff", "fcfe")


def market(db, row):
    """Trailing 252 excess returns. Never fill a missing exchange session."""
    p = db.execute("""
        with sessions as (
            select day from calendar where day < ? order by day desc limit 253
        )
        select s.day, d.archive_adjusted as price, f."Mkt-RF" as excess, f.RF as rf
        from sessions s left join daily d on d.day=s.day and d.security_id=?
        left join ff_ff5_daily f on f.date=s.day order by s.day
        """, [row.day, row.security_id]).df()
    if len(p) != 253 or not p.day.is_unique:
        return dict(market_status="short_or_ambiguous_history")
    a = p[["price", "excess", "rf"]].to_numpy(dtype=float)
    if not np.isfinite(a).all() or (a[:, 0] <= 0).any() or (a[:, 2] <= -1).any():
        return dict(market_status="missing_or_invalid_history")
    x = a[1:, 1]
    y = a[1:, 0] / a[:-1, 0] - 1 - a[1:, 2]
    if np.ptp(x) == 0 or not np.isfinite(y).all() or np.ptp(y) == 0:
        return dict(market_status="degenerate_regression")
    beta = float(linregress(x, y).slope)
    rf = float(np.expm1(4 * np.log1p(a[-63:, 2]).sum()))
    ke = rf + beta * PREMIUM
    if not np.isfinite([rf, beta, ke]).all() or not 0 < ke <= 1:
        return dict(market_status="equity_cost_out_of_domain")
    return dict(market_status="estimated", prices_from=p.day.iloc[0],
                prices_through=p.day.iloc[-1], rf_from=p.day.iloc[-63],
                beta=beta, annual_rf=rf, assumed_premium=PREMIUM, equity_cost=ke)


def capital(r, previous):
    """USD. No missing component is treated as zero or inferred from the quote."""
    if r["net_borrowing"] is not None:
        r["fcfe"] = r["cash_proxy"] + r["net_borrowing"]
    if r["pretax"] is None or r["pretax"] <= 0 or r["tax"] is None:
        return "missing_tax_or_nonpositive_pretax"
    tax = r["tax"] / r["pretax"]
    if not 0 <= tax <= 1:
        return "effective_tax_out_of_domain"
    r["effective_tax"] = tax
    if r["interest"] is None or r["interest"] < 0:
        return "interest_unavailable"
    r["fcff"] = r["cash_proxy"] + r["interest"] * (1 - tax)
    debt, liquid = r["gross_debt"], r["cash"]
    if debt is None or debt < 0 or previous is None or previous < 0:
        return "incomplete_debt_history"
    r["prior_debt"] = previous
    avg = (debt + previous) / 2
    if avg == 0:
        if r["interest"] != 0:
            return "interest_without_debt"
        # Explicit zero debt in BOTH reports, no debt contribution to WACC.
        kd = 0.0
    else:
        kd = r["interest"] / avg
    if not 0 <= kd <= 1:
        return "debt_cost_out_of_domain"
    r.update(debt_cost=kd, debt_weight=debt / (debt + r["market_cap"]))
    if r["equity_cost"] is not None:
        r["wacc"] = float(wacc(r["equity_cost"], kd, r["debt_weight"], tax))
    if liquid is None or liquid < 0:
        return "missing_cash_bridge"
    return "available"


def _case(r, path, shock):
    """One common shock. Higher growth coincides with a lower equity hurdle."""
    growth = r["growth"] + 0.03 * shock
    terminal = TERMINAL + 0.005 * shock
    rate = r["equity_cost"] - 0.01 * shock
    if path == "fcff":
        rate = wacc(rate, r["debt_cost"], r["debt_weight"], r["effective_tax"])
    if np.any(rate > 1) or np.any(rate <= terminal):
        raise ValueError("invalid discount spread")
    pv, tv = dcf(r[path], growth, rate, terminal)
    if path == "fcff":
        equity, unit = bridge(pv, r["cash"], r["gross_debt"], r["share_count"])
    else:
        equity, unit = pv, pv / r["share_count"]
    if not np.isfinite([pv, tv, equity, unit]).all() or np.any(pv <= 0):
        raise ValueError("invalid discounted value")
    return dict(growth=growth, terminal=terminal, rate=rate, present_value=pv,
                terminal_fraction=tv / pv, equity=equity, per_share=unit)


def prices(r, path, shocks):
    """Return all named stresses. Withhold the interval if any draw is inadmissible."""
    cases = []
    if path == "fcff" and r["capital_status"] != "available":
        return r["capital_status"], cases
    if r[path] is None or not np.isfinite(r[path]) or r[path] <= 0:
        return "missing_or_nonpositive_cash_flow", cases
    if r["equity_cost"] is None:
        return r["market_status"], cases
    if r["growth"] is None:
        return "revenue_growth_unavailable", cases
    for name, shock in [("bear", -1), ("base", 0), ("bull", 1)]:
        case = dict(path=path, scenario=name, status="inadmissible")
        try:
            results = _case(r, path, shock)
        except (ValueError, ArithmeticError):
            cases.append(case)
            continue
        case.update(status="priced", **results)
        cases.append(case)
        if name == "base":
            r[path + "_per_share"] = float(results["per_share"])
            # The inverse is a scalar DCF equation. Match the cash-flow claim
            # to its own market target, even though the helper names it market_cap.
            target = r["market_cap"]
            if path == "fcff":
                target += r["gross_debt"] - r["cash"]
            r[path + "_reverse_target"] = target
            if np.isfinite(target) and target > 0:
                r["implied_growth_" + path] = implied_growth(
                    r[path], target, results["rate"], TERMINAL
                )
    if r[path + "_per_share"] is None:
        return "base_out_of_domain", cases
    r[path + "_interval_status"] = "inadmissible_support"
    if all(c["status"] == "priced" for c in cases):
        try:
            values = _case(r, path, shocks)["per_share"]
        except (ValueError, ArithmeticError):
            return "priced", cases
        for q, value in zip(("p05", "p50", "p95"), np.quantile(values, [.05, .5, .95])):
            r[path + "_" + q] = float(value)
        r[path + "_interval_status"] = "conditional_scenarios"
    return "priced", cases
