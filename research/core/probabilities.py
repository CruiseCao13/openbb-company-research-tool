"""Exploratory 21-session distributions. No collection or investment policy."""
from __future__ import annotations

from dataclasses import dataclass
from math import ceil, isfinite
from statistics import median

from .finance import total_wealth
from .math import max_drawdown

HORIZON = 21
WINDOWS = (6, 12, 18)
LABELS = ("below_-10pct", "[-10pct,0)", "[0,10pct)", "at_least_10pct")
VERSION = "paired-blocks/1"


@dataclass(frozen=True)
class Blocks:
    days: tuple[str, ...]
    returns: tuple[float, ...]
    drawdowns: tuple[float, ...]


def blocks(frame, days, count):
    """Compute non-overlapping USD returns on an independently supplied grid."""
    days = tuple(days)
    if count not in WINDOWS or len(days) != count * HORIZON + 1:
        raise ValueError("wrong_window_length")
    if tuple(frame.index) != days or not frame.index.is_unique or not frame.index.is_monotonic_increasing:
        raise ValueError("schedule_mismatch")
    if not frame["split_ratio"].eq(1).all():
        raise ValueError("already_split_adjusted")
    wealth = total_wealth(frame, basis="split_adjusted")
    returns, drawdowns = [], []
    for start in range(0, len(days)-1, HORIZON):
        path = wealth.iloc[start:start+HORIZON+1]
        gross = float(path.iloc[-1]) / float(path.iloc[0])
        drawdown = max_drawdown(path)
        if not isfinite(gross) or gross <= 0 or not isfinite(drawdown):
            raise ValueError("invalid_wealth_ratio")
        # Stabilize comparisons at 0 and +/-10% after floating point compounding.
        returns.append(round(gross - 1, 12))
        drawdowns.append(round(drawdown, 12))
    return Blocks(days, tuple(returns), tuple(drawdowns))


def _binary(events):
    # SciPy is optional for the base wheel. The panel uses the monitor extra.
    from scipy.stats import beta

    n, k = len(events), sum(events)
    if not n:
        raise ValueError("empty_sample")
    lo, hi = beta.ppf([0.025, 0.975], k+1, n-k+1)
    return dict(count=k, n=n, observed=k/n, probability=(k+1)/(n+2),
                parameter_interval_95=[float(lo), float(hi)])


def score_loss(probability, realized_return):
    """One squared probability error. The reference always predicts 0.5."""
    if not isfinite(realized_return) or not 0 <= probability <= 1:
        raise ValueError("invalid_score_input")
    loss = int(realized_return < 0)
    error = (probability - loss)**2
    return dict(realized_return=realized_return, loss=loss, probability=probability,
                brier=error, reference_brier=0.25, improvement=0.25-error)


def _aligned(a, b):
    if a.days != b.days or len(a.returns) != len(b.returns):
        raise ValueError("unaligned_blocks")


def distribution(sample, benchmark=None, *, cost_bps=20):
    """Four-band Dirichlet posterior and separate marginal event estimates."""
    if type(cost_bps) not in (int, float) or not 0 <= cost_bps < 10000:
        raise ValueError("invalid_round_trip_cost")
    values = sample.returns
    n = len(values)
    if n not in WINDOWS or len(sample.drawdowns) != n:
        raise ValueError("wrong_block_count")
    buckets = [sum(r >= x for x in (-0.1, 0, 0.1)) for r in values]
    counts = [buckets.count(i) for i in range(4)]
    loss = _binary([r < 0 for r in values])
    k = loss["count"]
    paired = None
    if benchmark is not None:
        _aligned(sample, benchmark)
        pairs = list(zip(values, benchmark.returns, strict=True))
        paired = dict(underperform=_binary([r < b for r, b in pairs]),
                      both_negative=_binary([r < 0 and b < 0 for r, b in pairs]),
                      ties=sum(r == b for r, b in pairs),
                      median_spread=median(r-b for r, b in pairs))
    return dict(
        start=sample.days[0], end=sample.days[-1], blocks=n,
        loss=loss, nonloss_probability=1-loss["probability"],
        bands=[dict(band=label, count=c, observed=c/n, probability=(c+0.5)/(n+2))
               for label, c in zip(LABELS, counts, strict=True)],
        loss_prior_sensitivity={f"Beta({a},{a})": (k+a)/(n+2*a) for a in (0.5, 1, 3)},
        historical_median=median(values), historical_worst=min(values),
        drawdown_at_least_10pct=_binary([d <= -0.1 for d in sample.drawdowns]),
        cost_scenario=dict(round_trip_bps=cost_bps,
                           loss=_binary([r < cost_bps/10000 for r in values])),
        paired=paired,
    )


def joint(samples):
    """All named issuers must be present. Each date block is a single trial."""
    if len(samples) < 2:
        raise ValueError("at_least_two_companies_required")
    first = next(iter(samples.values()))
    for sample in samples.values():
        _aligned(first, sample)
    counts = [sum(r < 0 for r in same_period)
              for same_period in zip(*(s.returns for s in samples.values()), strict=True)]
    threshold = ceil(len(samples)/2)
    return dict(companies=list(samples), minimum_losers=threshold,
                losing_companies_by_block=counts,
                at_least_half_negative=_binary([k >= threshold for k in counts]),
                all_negative=_binary([k == len(samples) for k in counts]))
