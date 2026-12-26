"""Canonical Python return and risk metrics.

Drawdown is a fractional loss relative to the running peak of the full
observed input series. It is not a total-return or calendar-completeness
claim. The basis of the supplied price series must be documented separately.
"""
from __future__ import annotations

import math
import sys
from numbers import Integral, Real

import pandas as pd

DRAWDOWN_FORMULA_VERSION = "drawdown-running-peak-v1"


def drawdown_path(close: pd.Series) -> pd.Series:
    """Compute drawdown before any display crop; reject invalid observations."""
    if close.empty or not _valid_price_index(close.index, None):
        raise ValueError("drawdown requires nonempty, ordered, unique observations")
    prices = _validated_prices(close)
    if prices is None:
        raise ValueError("drawdown requires finite, positive numeric prices")
    return prices / prices.cummax() - 1.0


def max_drawdown(close: pd.Series) -> float:
    """Worst fractional loss in the observed window, NaN for invalid input."""
    try:
        return float(drawdown_path(close).min())
    except ValueError:
        return float("nan")


def _positive_period_count(value: int, name: str) -> int:
    """Reject booleans, fractions, nonfinite values and impractical integer sizes."""
    if isinstance(value, bool) or not isinstance(value, Integral) or not 1 <= value <= sys.maxsize:
        raise ValueError(f"{name} must be a positive integer")
    return int(value)


def _valid_price_index(index: pd.Index, expected_index: pd.Index | None) -> bool:
    """An expected index must come from a separately verified observation schedule."""
    if isinstance(index, pd.MultiIndex) or index.hasnans or not index.is_unique or not index.is_monotonic_increasing:
        return False
    return expected_index is None or index.equals(expected_index)


def _validated_prices(close: pd.Series) -> pd.Series | None:
    """No imputation or deletion of invalid observations."""
    if (not pd.api.types.is_numeric_dtype(close.dtype)
            or pd.api.types.is_bool_dtype(close.dtype)
            or pd.api.types.is_complex_dtype(close.dtype)):
        return None
    prices = close.astype(float)
    if not prices.map(math.isfinite).all() or not (prices > 0).all():
        return None
    return prices


def rolling_return(close: pd.Series, trading_days: int, *, expected_index: pd.Index | None = None) -> float:
    """Return over n observed intervals; not a calendar-period return.

    Validate every price in the required window and the full index. If provided,
    expected_index is the independently verified schedule for the entire series.
    """
    trading_days = _positive_period_count(trading_days, "trading_days")
    if len(close) <= trading_days or not _valid_price_index(close.index, expected_index):
        return float("nan")
    prices = _validated_prices(close.iloc[-(trading_days + 1):])
    if prices is None:
        return float("nan")
    result = float(prices.iloc[-1]) / float(prices.iloc[0]) - 1
    return result if math.isfinite(result) else float("nan")

def periodic_rate(annual_rate: float, periods_per_year: int) -> float:
    """Constant compound-equivalent period rate from an effective annual rate."""
    periods = _positive_period_count(periods_per_year, "periods_per_year")
    if (isinstance(annual_rate, bool) or not isinstance(annual_rate, Real)
            or not math.isfinite(annual_rate) or annual_rate <= -1):
        raise ValueError("annual rate must be finite and greater than -1")
    return math.expm1(math.log1p(annual_rate) / periods)


def period_returns(close: pd.Series, *, expected_index: pd.Index) -> pd.Series:
    """Simple returns without imputation. The caller supplies the schedule."""
    if (len(close) < 2 or expected_index is None
            or not _valid_price_index(close.index, expected_index)):
        raise ValueError("requires matching ordered sessions and two or more observations")
    prices = _validated_prices(close)
    if prices is None:
        raise ValueError("positive finite prices required")
    returns = prices.pct_change(fill_method=None).iloc[1:]
    if not returns.map(math.isfinite).all() or (returns <= -1).any():
        raise ValueError("price ratio outside representable range")
    return returns


def log_returns(close: pd.Series, *, expected_index: pd.Index) -> pd.Series:
    """Natural log returns on the same validated schedule as simple returns."""
    return period_returns(close, expected_index=expected_index).map(math.log1p)


def sample_volatility(returns, periods_per_year):
    """Sample standard deviation scaled to the supplied observation frequency."""
    periods = _positive_period_count(periods_per_year, "periods_per_year")
    if len(returns) < 2:
        return float("nan")
    scale = float(returns.abs().max())
    if scale == 0:
        return 0.0
    return float((returns / scale).std(ddof=1)) * scale * math.sqrt(periods)


def sharpe_ratio(close, risk_free_rate, annualization_days, *, expected_index):
    """Annualized arithmetic differential return divided by sample volatility."""
    rf = periodic_rate(risk_free_rate, annualization_days)
    returns = period_returns(close, expected_index=expected_index)
    if len(returns) < 2:
        return float("nan")
    scale = float(returns.abs().max())
    if scale == 0:
        return float("nan")
    normalized = returns / scale
    sigma = sample_volatility(normalized, 1)
    if sigma == 0:
        return float("nan")
    value = (float(normalized.mean()) - rf / scale) * math.sqrt(annualization_days) / sigma
    return value if math.isfinite(value) else float("nan")


def sortino_ratio(close: pd.Series, risk_free_rate: float = 0.0, annualization_days: int = 252, *, expected_index: pd.Index | None = None) -> float:
    """Annualized arithmetic excess return / target downside deviation.

    The annual MAR is effective and is converted to a per-period target.
    All observations contribute to the lower partial second moment.
    Dated or otherwise non-positional data requires an independently verified
    expected schedule. A zero denominator or invalid data yields NaN.
    A supplied schedule must match the entire series, and annualization_days
    must correspond to its observation frequency.
    """
    annualization_days = _positive_period_count(annualization_days, "annualization_days")
    target = periodic_rate(risk_free_rate, annualization_days)
    if len(close) < 2 or not _valid_price_index(close.index, expected_index):
        return float("nan")
    if expected_index is None:
        # Only consecutive integer positions are an implicit observation schedule.
        if not pd.api.types.is_integer_dtype(close.index.dtype):
            return float("nan")
        if any(int(b) - int(a) != 1 for a, b in zip(close.index[:-1], close.index[1:])):
            return float("nan")
    prices = _validated_prices(close)
    if prices is None:
        return float("nan")
    returns = prices.pct_change(fill_method=None).iloc[1:]
    if not returns.map(math.isfinite).all():
        return float("nan")
    try:
        excess = returns - target
        scale = float(excess.abs().max())
        if scale == 0 or not math.isfinite(scale):
            return float("nan")
        # Scale mean and downside separately: squaring large raw returns can
        # overflow, while a common scale can underflow small negative returns.
        mean = float((excess / scale).mean()) * scale
        shortfalls = -excess.clip(upper=0)
        shortfall_scale = float(shortfalls.max())
        if shortfall_scale == 0:
            return float("nan")
        downside = shortfall_scale * math.sqrt(float((shortfalls / shortfall_scale).pow(2).mean()))
        if downside == 0 or not math.isfinite(downside):
            return float("nan")
        result = (mean / downside) * math.sqrt(annualization_days)
    except OverflowError:
        return float("nan")
    return result if math.isfinite(result) else float("nan")


