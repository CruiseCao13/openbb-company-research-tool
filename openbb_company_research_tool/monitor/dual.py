"""Translate standardized inputs to FinanceToolkit 2.1.4 model functions only."""
from hashlib import sha256
import json
import math
from importlib.metadata import version

import numpy as np
import pandas as pd
from financetoolkit.models import intrinsic_model, wacc_model
from financetoolkit.performance import performance_model as perf
from financetoolkit.ratios import liquidity_model as liq, profitability_model as prof
from financetoolkit.ratios import solvency_model as solv, valuation_model as val
from financetoolkit.risk import cvar_model, risk_model, var_model

from research.core.finance import dcf_path, wacc
from research.core.math import periodic_rate
from research.verification import METRICS, verify_returns

TOOLKIT = version("financetoolkit")


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def compare(name, value, other, unit, method, reason=None, *, atol=1e-12, rtol=1e-9):
    values = [float(v) if v is not None and math.isfinite(v) else None for v in (value, other)]
    a, b = values
    error = None if None in values else a - b
    if error is None:
        status = "UNDEFINED"
    elif reason:
        status = "DEFINITION_MISMATCH"
    else:
        status = "MATCH" if math.isclose(a, b, abs_tol=atol, rel_tol=rtol) else "MISMATCH"
    return dict(metric=name, unit=unit, formula=method, formula_version="1.0.0",
                value=a, toolkit=b, difference=error, status=status, atol=atol, rtol=rtol,
                reason=reason or ("undefined input or denominator" if error is None else
                                  "within tolerance" if status == "MATCH" else "outside tolerance"))


def market(request, benchmark, weight=.5):
    """One exact common window. The two-asset allocation is a diagnostic fixture."""
    primary, reference = verify_returns(request), verify_returns(benchmark)
    if not primary.get("metrics") or not reference.get("metrics"):
        return dict(status="INSUFFICIENT_DATA", diagnostics=[r["diagnostics"] for r in (primary, reference)])
    if (primary["inputs"]["sessions_sha256"] != reference["inputs"]["sessions_sha256"]
            or any(request[k] != benchmark[k] for k in ("frequency", "periods_per_year", "annual_rf"))
            or not 0 <= weight <= 1):
        raise ValueError("different windows, annualization or invalid diagnostic weight")

    def adjacent(req):
        frame = pd.DataFrame(req["observations"]).set_index("date")
        return (((frame.close + frame.dividend) * frame.split_ratio / frame.close.shift(1)) - 1).iloc[1:]

    x, b = adjacent(request), adjacent(benchmark)
    p, confidence = request["periods_per_year"], request["confidence"]
    f = periodic_rate(request["annual_rf"], p)
    target = periodic_rate(request["annual_target"], p)
    if len(x) < 2:
        return dict(status="INSUFFICIENT_DATA", primary=primary)
    scale = math.sqrt(p)
    levels = pd.concat([pd.Series([1.]), 1+x], ignore_index=True).cumprod()
    returns = pd.concat([x, b], axis=1, keys=["asset", "benchmark"])
    cov = perf.get_covariance_matrix(returns)
    corr = perf.get_correlation_matrix(returns)
    cov_ref = np.cov(x, b, ddof=1)
    beta = cov_ref[0, 1] / cov_ref[1, 1] if cov_ref[1, 1] > 0 else math.nan
    ft_beta = float(perf.get_beta(x, b)) if b.var() > 0 else math.nan
    # FinanceToolkit's ungrouped Series Sharpe returns a vector of standardized returns.
    other = dict(total_return=perf.get_compound_growth_rate(levels, 1),
                 annualized_return=perf.get_compound_growth_rate(levels, len(x)/p),
                 max_drawdown=risk_model.get_max_drawdown(pd.concat([pd.Series([0.]), x], ignore_index=True)),
                 volatility=math.sqrt(cov.iloc[0, 0]) * scale,
                 sharpe=perf.get_sharpe_ratio(x-f).mean()*scale if x.std() > 0 else None,
                 sortino=perf.get_sortino_ratio(x-target)*scale if x[x < target].std() > 0 else None,
                 var=-var_model.get_var_historic(x, 1-confidence),
                 expected_shortfall=-cvar_model.get_cvar_historic(x, 1-confidence))
    reasons = {"sortino": "Toolkit uses negative subset sample deviation, kernel uses all-period LPM2",
               "var": "Toolkit interpolates percentiles, kernel uses inverse empirical CDF",
               "expected_shortfall": "Toolkit averages all observations beyond its percentile, kernel uses fractional mass"}
    checks = {}
    for key, v in other.items():
        spec = METRICS[key]
        checks[key] = compare(key, primary["metrics"][key]["value"], v, spec[1], spec[0],
                              reasons.get(key), atol=spec[2], rtol=spec[3])
    def pair(key, own, ft, formula, unit="ratio", atol=1e-12):
        checks[key] = compare(key, own, ft, unit, formula, atol=atol, rtol=2e-10)
    pair("beta", beta, ft_beta, "cov(r,b)/var(b)")
    pair("alpha", (np.mean(x)-f-beta*(np.mean(b)-f))*p,
         perf.get_jensens_alpha(x, f, ft_beta, b).mean()*p,
         "P * mean(r-f-beta*(b-f))", "annual_decimal", 2e-11)
    pair("covariance", cov_ref[0, 1], cov.iloc[0, 1], "sample covariance", "period_return_squared", 2e-15)
    correlation = np.corrcoef(x, b)[0, 1] if x.std() > 0 and b.std() > 0 else None
    pair("correlation", correlation, corr.iloc[0, 1], "Pearson r")
    weights = np.array([weight, 1-weight])
    std = (returns @ weights).std()
    pair("risk_contribution", weight*(returns @ weights).cov(x)/std*scale if std else None,
         weight*(cov.values @ weights)[0]/math.sqrt(weights @ cov.values @ weights)*scale if std else None,
         "w_i * (Sigma w)_i / sigma_portfolio * sqrt(P)", "annual_volatility")
    return dict(status="PARTIAL" if any(c["status"] == "UNDEFINED" for c in checks.values()) else "SUCCESS",
                data_quality="LIMITED", checks=checks, toolkit_version=TOOLKIT,
                inputs=primary["inputs"], input_digest=primary["input_digest"],
                benchmark_digest=reference["input_digest"], assumptions=primary["assumptions"],
                diagnostic_weight=weight, benchmark_annualized=reference["metrics"]["annualized_return"]["value"],
                sources=primary["sources"]+reference["sources"], limitations=primary["limitations"])


def capital(price, shares, interest, debt, rf, beta, market_return, tax, pretax):
    args = [price, shares, interest, debt, rf, beta, market_return, tax, pretax]
    if not all(type(x) in (float, int) and math.isfinite(x) for x in args):
        raise ValueError("finite capital inputs required")
    if min(price, shares, debt, pretax) <= 0 or not 0 <= tax <= pretax:
        raise ValueError("unusable capital inputs")
    ke = rf + beta * (market_return-rf)
    result = wacc(ke, interest/debt, debt/(price*shares+debt), tax/pretax)
    check = wacc_model.get_weighted_average_cost_of_capital(*(pd.Series([x]) for x in args))
    return compare("wacc", result, check.loc["Weighted Average Cost of Capital"].iloc[0],
                   "annual_decimal", "CAPM * E/V + interest/D * D/V * (1-tax/pretax)", atol=1e-13, rtol=1e-11)


def discount(cash, growth, rate, terminal, years):
    if type(years) is not int or not 1 <= years <= 1000:
        raise ValueError("invalid horizon")
    pv = dcf_path(cash, [growth]*years, rate, terminal, cash_flow="FCFF",
                  discount_basis="WACC", cash_units="nominal", rate_units="nominal")
    ft = intrinsic_model.get_intrinsic_value(cash, growth, terminal, rate, 0., 0., 1., years)
    return compare("dcf", pv["value"], ft.loc["Enterprise Value"].iloc[0], "USD",
                   "year-end FCFF discounted at WACC plus terminal perpetuity",
                   "Toolkit 2.1.4 discounts the initial base flow as year one and shifts projections",
                   atol=1e-6, rtol=1e-10)


def statements(x):
    """Per-field availability and single-engine ratios, never reported as independent matches."""
    rules = {
        "roe": (prof.get_return_on_equity, "income avg_equity"),
        "roa": (prof.get_return_on_assets, "income avg_assets"),
        "roic_toolkit": (prof.get_return_on_invested_capital, "income dividends avg_equity avg_debt"),
        "net_margin": (prof.get_net_profit_margin, "income revenue"),
        "operating_margin": (prof.get_operating_margin, "operating revenue"),
        "current_ratio": (liq.get_current_ratio, "current_assets current_liabilities"),
        "debt_assets": (solv.get_debt_to_assets_ratio, "debt assets"),
        "interest_coverage": (prof.get_interest_coverage_ratio, "operating interest"),
        "cfo_margin": (liq.get_operating_cash_flow_sales_ratio, "cfo revenue"),
        "pe": (val.get_price_to_earnings_ratio, "price eps"),
        "pb": (val.get_price_to_book_ratio, "price book_per_share"),
        "ps": (np.divide, "market_cap revenue"),
        "ev_ebitda": (val.get_ev_to_ebitda_ratio, "enterprise_value operating da"),
    }
    result = {}
    for key, (func, labels) in rules.items():
        missing = [k for k in labels.split() if x.get(k) is None]
        value = None
        if not missing:
            args = [x[k] for k in labels.split()]
            try:
                if key in ("pe", "pb", "ps") and args[-1] <= 0:
                    raise ValueError("nonpositive denominator")
                if key == "ev_ebitda" and sum(args[1:]) <= 0:
                    raise ValueError("nonpositive EBITDA")
                value = float(func(*args))
            except (ValueError, ZeroDivisionError):
                pass
        result[key] = dict(value=value, unit="multiple" if key in ("pe", "pb", "ps", "ev_ebitda") else "ratio",
                           method=func.__name__, fields=labels.split(), missing=missing,
                           status="INSUFFICIENT_DATA" if missing else "UNDEFINED" if value is None else "SUCCESS")
    return result


def binary_check(probability, probability_source, distribution_source, epsilon, shock):
    """Verify the retained +/-1 experiment with a -5 tail and the original risk cap."""
    from scipy.optimize import minimize_scalar
    from research.risk.binary import bounded, LAMBDA
    if not all(isinstance(v, str) and v.strip() for v in (probability_source, distribution_source)):
        raise ValueError("explicit external scenario and distribution sources required")
    if not all(type(x) in (int, float) and 0 <= x <= 1 for x in (probability, epsilon, shock)) or shock == 1:
        raise ValueError("invalid experiment probability")
    q = max(0., probability-epsilon)
    optimum = max(0., 2*probability-1)
    def loss(w):
        return -probability*math.log1p(w)-(1-probability)*math.log1p(-w)
    numerical = minimize_scalar(loss, bounds=(0., 1.), method="bounded", options={"xatol": 1e-12})
    if not numerical.success:
        raise ArithmeticError("independent optimizer failed")
    scaled = bounded(probability, epsilon, shock)
    moment = (1-shock)*(q*(1+scaled)**(-LAMBDA)+(1-q)*(1-scaled)**(-LAMBDA)) + shock*(1-5*scaled)**(-LAMBDA)
    return dict(binary_fraction=optimum, independent_fraction=numerical.x, constrained_fraction=scaled,
                probability=probability, probability_source=probability_source, distribution_source=distribution_source,
                epsilon=epsilon, shock_probability=shock, return_outcomes=[1, -1, -5], moment=moment,
                constraints_satisfied=bool(0 <= scaled <= .19 and moment <= 1+1e-10),
                status="MATCH" if abs(numerical.x-optimum) <= 5e-8 else "MISMATCH",
                limitations=["hypothetical_probability_only", "historical_frequency_is_not_a_forecast"])
