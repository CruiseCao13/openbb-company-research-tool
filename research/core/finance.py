"""Research math v1. Returns in fractions, valuations in input currency units."""
import math
from fractions import Fraction
from numbers import Real
import numpy as np
import pandas as pd

from .math import (
    _positive_period_count, drawdown_path, max_drawdown, period_returns,
    periodic_rate, sample_volatility, sharpe_ratio, sortino_ratio,
)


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


def action_ledger(frame, wealth, *, basis):
    """Decompose event intervals on the validated total_wealth share basis."""
    if basis not in ("raw", "split_adjusted") or not frame.index.equals(wealth.index):
        raise ValueError("different action and wealth basis or schedule")
    mask = (frame.dividend > 0) | (frame.split_ratio != 1)
    events = []
    for i in np.flatnonzero(mask.to_numpy()):
        row = frame.iloc[i]
        if i == 0 or row.split_ratio <= 0 or (basis == "split_adjusted" and row.split_ratio != 1):
            raise ValueError("opening or incompatible corporate action")
        # Sparse events only. Keep ratios exact until the final conversion to
        # avoid intermediate overflow for offsetting changes in price and shares.
        multiplier = Fraction(str(row.split_ratio)) / Fraction(str(frame.close.iloc[i-1]))
        events.append(dict(date=frame.index[i], split_ratio=float(row.split_ratio),
                           dividend_per_share=float(row.dividend),
                           price_return=float(multiplier * Fraction(str(row.close)) - 1),
                           cash_return=float(multiplier * Fraction(str(row.dividend))),
                           interval_return=float(wealth.iloc[i]) / float(wealth.iloc[i-1]) - 1))
    return dict(events=events, event_coverage="caller_declared",
                split_treatment="explicit" if basis == "raw" else "included_in_prices")


def tail_loss(returns, confidence=0.95):
    """One-period loss at the inverse empirical CDF and exact worst tail mass."""
    values = np.asarray(returns)
    if values.ndim != 1 or not values.size or values.dtype.kind not in "fiu" or not np.isfinite(values).all():
        raise ValueError("finite returns required")
    losses = np.sort(-values.astype(float))[::-1]
    if isinstance(confidence, bool) or not isinstance(confidence, Real) or not 0 < confidence < 1:
        raise ValueError("confidence must be between zero and one")
    # Exact decimal mass avoids a spurious extra observation at e.g. 0.95 * 20.
    tail = 1 - Fraction(str(confidence))
    units = len(losses) * tail.numerator
    full, remainder = divmod(units, tail.denominator)
    boundary = float(losses[full])
    if not full:
        return boundary, boundary
    scale = float(np.abs(losses[:full + 1]).max())
    if not scale:
        return 0., 0.
    # Preserve the original integer-weight arithmetic for ordinary values.
    if scale <= np.finfo(float).max / (units + tail.denominator):
        numerator = tail.denominator * float(losses[:full].sum()) + remainder * boundary
        return boundary, numerator / units
    subtotal = math.fsum(losses[:full] / scale)
    weight = remainder / tail.denominator
    es = (subtotal + weight * (boundary / scale)) / (full + weight) * scale
    return boundary, es


def path_metrics(wealth, sessions, *, periods_per_year, annual_rf, annual_target, confidence):
    """One wealth path. Undefined metrics cannot invalidate other metrics."""
    periods = _positive_period_count(periods_per_year, "periods_per_year")
    returns = period_returns(wealth, expected_index=sessions)
    var, es = tail_loss(returns, confidence)
    errors = {}
    total = float(wealth.iloc[-1]) / float(wealth.iloc[0]) - 1
    try:
        annual = math.expm1((math.log(wealth.iloc[-1]) - math.log(wealth.iloc[0]))
                            * periods / len(returns))
    except OverflowError:
        annual = None
    if annual is None or annual <= -1:
        annual = None
        errors["annualized_return"] = "annualized_return_out_of_range"
    vol = sample_volatility(returns, periods)
    sharpe = sharpe_ratio(wealth, annual_rf, periods, expected_index=sessions)
    sortino = sortino_ratio(wealth, annual_target, periods, expected_index=sessions)
    result = dict(total_return=total, annualized_return=annual, volatility=vol,
                  max_drawdown=max_drawdown(wealth), sharpe=sharpe, sortino=sortino,
                  var=var, expected_shortfall=es)
    if len(returns) < 2:
        errors.update(volatility="requires_two_returns", sharpe="requires_two_returns")
    elif vol == 0:
        errors["sharpe"] = "zero_sample_volatility"
    if not (returns < periodic_rate(annual_target, periods)).any():
        errors["sortino"] = "zero_target_downside"
    for key, value in result.items():
        if value is None or not math.isfinite(value):
            errors.setdefault(key, "numeric_range")
            result[key] = None
    return result, errors


def risk(wealth, sessions, *, periods_per_year=252, annual_rf=0.0, annual_target=0.0):
    """Legacy panel fields. Defaults retain the daily 252/zero-rate protocol."""
    if (len(wealth) < 2 or not wealth.index.equals(sessions)
            or not wealth.columns.is_unique or not len(wealth.columns)):
        raise ValueError("schedule or column mismatch")
    metrics, diagnostics = {}, {}
    for name, w in wealth.items():
        v, errors = path_metrics(w, sessions, periods_per_year=periods_per_year,
                                 annual_rf=annual_rf, annual_target=annual_target, confidence=.95)
        x = period_returns(w, expected_index=sessions)
        metrics[name] = dict(total=v["total_return"], mean_daily=float(x.mean()),
                             variance_daily=float(x.var()) if len(x) >= 2 else None,
                             quantiles=x.quantile([.05, .5, .95]).tolist(),
                             volatility=v["volatility"], sharpe=v["sharpe"], sortino=v["sortino"],
                             max_drawdown=v["max_drawdown"], var95=v["var"], es95=v["expected_shortfall"])
        diagnostics[name] = errors
    r = wealth.pct_change(fill_method=None).iloc[1:]

    def matrix(table):
        return table.astype(object).where(np.isfinite(table), None).to_dict()

    cov = (r.cov() * periods_per_year if len(r) >= 2 else
           pd.DataFrame(np.nan, index=r.columns, columns=r.columns))
    return dict(assets=metrics, annual_covariance=matrix(cov), correlation=matrix(r.corr()),
                diagnostics=diagnostics)


def _valuation_vector(value):
    # Inspect sequences before NumPy promotes a mixed [float, True] to float.
    if isinstance(value, (list, tuple)) and any(
            isinstance(x, (bool, np.bool_)) or not isinstance(x, Real) for x in value):
        raise ValueError("expected real numbers in a single dimension")
    data = np.asarray(value)
    if data.ndim > 1 or not data.size or data.dtype.kind not in "iuf" or np.ma.isMaskedArray(value):
        raise ValueError("expected a scalar or a nonempty numeric vector")
    with np.errstate(over="raise", invalid="raise"):
        data = data.astype(float, copy=False)
    if not np.isfinite(data).all():
        raise ValueError("nonfinite valuation input")
    return data


def _scenarios(*values):
    # Reject silent Cartesian products and positional joins of different labels.
    indices = [v.index for v in values if isinstance(v, pd.Series)]
    if any(not idx.is_unique or len(idx.dropna()) != len(idx) or not idx.equals(indices[0])
           for idx in indices):
        raise ValueError("scenario labels must be complete, unique and aligned")
    arrays = [_valuation_vector(v) for v in values]
    if len({len(v) for v in arrays if v.ndim}) > 1:
        raise ValueError("scenario vectors must be the same length")
    return np.broadcast_arrays(*arrays)


def wacc(equity_cost, debt_cost, debt_weight, tax):
    """Scalar or paired scenarios. Inputs are fractions and debt cost is pre-tax."""
    e, d, w, t = _scenarios(equity_cost, debt_cost, debt_weight, tax)
    if any(((x < 0) | (x > 1)).any() for x in (e, d, w, t)):
        raise ValueError("invalid cost, weight or tax")
    costs = e * (1 - w) + d * w * (1 - t)
    for value in (equity_cost, debt_cost, debt_weight, tax):
        if isinstance(value, pd.Series):
            return pd.Series(costs, index=value.index)
    return costs


def _discount(cash, growth, rate, terminal, years):
    f, k, t = np.broadcast_arrays(cash, rate, terminal)
    if (any(not np.isfinite(x).all() for x in (f, k, t))
            or ((f <= 0) | (t <= -1) | (k <= t) | (k <= 0)).any()):
        raise ValueError("invalid cash flow or discount/growth relationship")
    with np.errstate(over="raise", invalid="raise", divide="raise", under="raise"):
        discounted, explicit = 1., 0.
        for year in range(1, (len(growth) if years is None else years) + 1):
            g = growth[year-1] if years is None else growth
            if not np.isfinite(g).all() or np.any(g <= -1):
                raise ValueError("invalid growth")
            ratio = (1 + g) / (1 + k)
            discounted = discounted * ratio if years is None else ratio**year
            explicit = explicit + discounted
        pv_terminal = f * discounted * (1 + t) / (k - t)
        return f * explicit + pv_terminal, pv_terminal


def dcf(cash, growth, rate, terminal, *, years=5):
    """Level growth, end-of-year cash flows. Arrays are independent scenarios."""
    years = _positive_period_count(years, "years")
    if years > 1000:
        raise ValueError("explicit horizon exceeds 1000 years")
    f, g, k, t = _scenarios(cash, growth, rate, terminal)
    return _discount(f, g, k, t, years)


def dcf_path(cash, growth_path, rate, terminal, *, cash_flow, discount_basis,
             cash_units, rate_units):
    """One explicit annual path. FCFF gives enterprise value, FCFE equity value."""
    if (cash_flow, discount_basis) not in (("FCFF", "WACC"), ("FCFE", "cost_of_equity")):
        raise ValueError("cash flow and discount basis do not match")
    if cash_units not in ("nominal", "real") or cash_units != rate_units:
        raise ValueError("nominal/real bases do not match")
    path = _valuation_vector(growth_path)
    f, k, t = (_valuation_vector(x) for x in (cash, rate, terminal))
    if path.ndim != 1 or len(path) > 1000 or any(x.ndim for x in (f, k, t)):
        raise ValueError("scalar inputs and one path of 1 to 1000 annual rates required")
    value, tv = _discount(f, path, k, t, None)
    return dict(value=float(value), discounted_terminal=float(tv), years=len(path),
                claim="enterprise" if cash_flow == "FCFF" else "equity")


def bridge(ev, liquid, debt, shares):
    if (
        not np.isfinite([liquid, debt, shares]).all()
        or min(liquid, debt) < 0
        or shares <= 0
        or not np.isfinite(ev).all()
    ):
        raise ValueError("invalid capital structure")
    equity = ev + liquid - debt
    return equity, equity / shares


def __getattr__(name):
    if name in {"scenarios", "veto"}:
        from research.legacy import policy
        return getattr(policy, name)
    raise AttributeError(name)
