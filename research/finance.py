"""Research math v1. Returns in fractions, valuations in input currency units."""
import math
import numpy as np
import pandas as pd

from scripts.research_math import drawdown_path, max_drawdown, sortino_ratio


def total_wealth(frame, *, basis):
    """One initial dollar at first close. Dividends per post-split share."""
    if basis not in ("raw", "split_adjusted"):
        raise ValueError("declare a price basis excluding dividend adjustments")
    data = frame[["close", "dividend", "split_ratio"]]
    if len(data) < 2 or any(t.kind not in "fiu" for t in data.dtypes):
        raise ValueError("numeric history required")
    if not np.isfinite(data.to_numpy()).all() or (data.iloc[:, 1:] < 0).any().any():
        raise ValueError("invalid corporate action")
    drawdown_path(data.close)  # shared strict price and index contract
    split = data.split_ratio.replace(0, 1) if basis == "raw" else 1
    shares = ((1 + data.dividend / data.close) * split).astype(float)
    shares.iloc[0] = 1.0
    wealth = shares.cumprod() * data.close / data.close.iloc[0]
    if not np.isfinite(wealth).all() or (wealth <= 0).any():
        raise ValueError("invalid wealth path")
    return wealth


def tail_loss(returns):
    """One-day empirical loss VaR95 and exact worst 5% mass, including ties."""
    values = np.asarray(returns)
    if values.ndim != 1 or not values.size or values.dtype.kind not in "fiu" or not np.isfinite(values).all():
        raise ValueError("finite returns required")
    losses = np.sort(-values.astype(float))[::-1]
    # 95th percentile by inverse empirical CDF, no interpolation
    full, remainder = divmod(len(losses), 20)
    return float(losses[full]), float((20 * losses[:full].sum() + remainder * losses[full]) / len(losses))


def risk(wealth, sessions):
    """Daily arithmetic excess vs zero, sample volatility, 252 sessions/year."""
    if len(wealth) < 3 or not wealth.index.equals(sessions) or not wealth.columns.is_unique:
        raise ValueError("schedule or column mismatch")
    for _, w in wealth.items():
        drawdown_path(w)
    r = wealth.pct_change(fill_method=None).iloc[1:]
    if not np.isfinite(r.to_numpy()).all() or (r.std() <= 0).any():
        raise ValueError("undefined risk or correlation")
    metrics = {}
    for name, x in r.items():
        w = wealth[name]
        var, es = tail_loss(x)
        ratio = sortino_ratio(w, expected_index=sessions)
        metrics[name] = dict(total=float(w.iloc[-1] / w.iloc[0] - 1),
                             mean_daily=float(x.mean()), variance_daily=float(x.var()),
                             quantiles=x.quantile([.05, .5, .95]).tolist(),
                             volatility=float(x.std() * math.sqrt(252)),
                             sharpe=float(x.mean() * math.sqrt(252) / x.std()),
                             sortino=ratio if math.isfinite(ratio) else None,
                             max_drawdown=max_drawdown(w), var95=var, es95=es)
    return dict(assets=metrics, annual_covariance=(r.cov() * 252).to_dict(),
                correlation=r.corr().to_dict())


def wacc(equity_cost, debt_cost, debt_weight, tax):
    inputs = np.stack(np.broadcast_arrays(equity_cost, debt_cost, debt_weight, tax))
    if not np.isfinite(inputs).all() or (inputs < 0).any() or (inputs > 1).any():
        raise ValueError("invalid cost, weight or tax")
    return equity_cost * (1 - debt_weight) + debt_cost * debt_weight * (1 - tax)


def dcf(cash, growth, rate, terminal):
    """Five explicit years, then constant growth. Return EV and discounted TV."""
    f, g, k, t = np.broadcast_arrays(cash, growth, rate, terminal)
    if any(not np.isfinite(x).all() for x in (f, g, k, t)) or (
            (f <= 0) | (g <= -1) | (t <= -1) | (k <= t) | (k <= 0)).any():
        raise ValueError("invalid cash flow or discount/growth relationship")
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        ratio = (1 + g) / (1 + k)
        pv_terminal = f * ratio**5 * (1 + t) / (k - t)
        return f * sum(ratio**i for i in range(1, 6)) + pv_terminal, pv_terminal


def scenarios(cash, tax):
    rows = {}
    for label, g, ke, t in [("low", .02, .115, .015), ("central", .07, .095, .025),
                            ("high", .12, .075, .035)]:
        k = wacc(ke, .05, .10, tax)
        ev, tv = dcf(cash, g, k, t)
        rows[label] = dict(growth=g, wacc=k, terminal_growth=t, ev=float(ev),
                           pv_terminal=float(tv), terminal_share=float(tv / ev))
    rng = np.random.default_rng(20241231)
    g, ke, t = [rng.triangular(*bounds, size=20000) for bounds in
                [(.02, .07, .12), (.075, .095, .115), (.015, .025, .035)]]
    k = wacc(ke, .05, .1, tax)
    ev, _ = dcf(cash, g, k, t)
    grid = [{"wacc": a, "terminal": b, "ev": float(dcf(cash, .07, a, b)[0])}
            for a in (.075, .09, .105) for b in (.015, .025, .035)]
    return dict(scenarios=rows, sensitivity=grid,
                simulated_ev_p05_p50_p95=np.quantile(ev, [.05, .5, .95]).tolist()), pd.DataFrame(
                    dict(g=g, k=k, t=t, ev=ev))


def veto(weights, es, *, evidence, model, liquidity, opportunity):
    """Negative research screen only. Illustrative limits, no positive permission."""
    reasons = ["execution_disabled"]
    for label, ok in [("evidence", evidence), ("model_uncertainty", model),
                      ("liquidity", liquidity), ("opportunity_cost", opportunity)]:
        if ok is not True:
            reasons.append(label)
    def valid(x):
        return type(x) in (float, int) and math.isfinite(x)
    if not weights or not all(valid(x) and 0 <= x <= .30 for x in weights) or sum(weights) > 1:
        reasons.append("weight_limits")
    if not valid(es) or es > .03:
        reasons.append("tail_risk")
    return dict(action="NO_ACTION", blockers=reasons, execution_allowed=False)
