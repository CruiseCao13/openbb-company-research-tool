"""Activity and distribution-adjusted bars for caller-supplied series."""
import numpy as np
import pandas as pd

from .finance import total_wealth


def index_bars(frame):
    # Index units. Ex-date buyers do not collect the overnight distribution.
    path = 100 * total_wealth(frame, basis="split_adjusted")
    opening = path.shift(1) * (frame.open + frame.dividend) / frame.close.shift(1)
    return pd.DataFrame(
        dict(
            Open=opening,
            Close=path,
            High=np.maximum(opening, path),
            Low=np.minimum(opening, path),
        )
    ).iloc[1:]


def activity(frame, path):
    f = frame.tail(80)
    if (
        len(f) != 80
        or not f.index.equals(path.tail(80).index)
        or not f.index.is_unique
        or not f.index.is_monotonic_increasing
    ):
        raise ValueError("unaligned activity sample")
    if (
        not np.isfinite(f[["close", "volume"]]).all().all()
        or (f[["close", "volume"]] <= 0).any().any()
    ):
        raise ValueError("invalid quote or volume")
    dollars = f.close * f.volume
    recent = dollars.iloc[-20:].median()
    prior = dollars.iloc[:-20].median()
    change = path.iloc[-1] / path.iloc[-21] - 1
    return dict(
        return20=change,
        median_volume20=f.volume.iloc[-20:].median(),
        turnover_proxy20=recent,
        turnover_proxy_prior60=prior,
        activity_ratio=recent / prior,
        high_activity=bool(recent > prior),
        decline=bool(change < 0),
        median_abs_return_per_million=(
            path.pct_change().abs().tail(20) / dollars.tail(20) * 1e6
        ).median(),
        sentiment_direction=None,
        net_flow=None,
        bid_ask_spread=None,
        market_depth=None,
    )


def __getattr__(name):
    if name in {"holdings", "compare", "CUSIP", "FILINGS"}:
        from research.legacy import activity as archived
        return getattr(archived, name)
    raise AttributeError(name)
