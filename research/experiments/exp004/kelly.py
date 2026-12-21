"""Synthetic IID binary opportunities only. Never accepts securities or emits orders."""

import numpy as np
from scipy.optimize import brentq

FLOOR = 0.8
ALPHA = 0.05
LAMBDA = np.log(ALPHA) / np.log(FLOOR)


def bounded(p, epsilon=0.05, shock=0.01):
    """Worst-case p haircut, and separate probability mass at -5."""
    if not 0 <= p <= 1 or not 0 <= epsilon <= 1 or not 0 <= shock < 1:
        raise ValueError("invalid scenario")
    q = max(0.0, p - epsilon)
    if (1 - shock) * (2 * q - 1) - 5 * shock <= 0:
        return 0.0

    def moment(f):
        return (
            (1 - shock) * (q * (1 + f) ** (-LAMBDA) + (1 - q) * (1 - f) ** (-LAMBDA))
            + shock * (1 - 5 * f) ** (-LAMBDA)
            - 1
        )

    limit = min(0.19, 2 * q - 1)
    return float(limit if moment(limit) <= 0 else brentq(moment, 1e-10, limit))


def paths(returns, f, guard):
    wealth = np.ones(len(returns))
    peak = wealth.copy()
    worst = np.zeros_like(wealth)
    for r in returns.T:
        # Limit a 5x loss to remaining distance to 80% of peak.
        size = (
            np.minimum(f, np.maximum(0.0, 1 - FLOOR * peak / wealth) / 5)
            if guard
            else f
        )
        wealth *= np.maximum(0.0, 1 + size * r)
        peak = np.maximum(peak, wealth)
        worst = np.maximum(worst, 1 - wealth / peak)
    return dict(
        median_end=float(np.median(wealth)),
        ruin=float(np.mean(wealth == 0)),
        drawdown_over_20=float(np.mean(worst > 0.2 + 1e-10)),
        max_drawdown=float(max(worst)),
    )


def simulate():
    rng = np.random.default_rng(4004)
    x, y, z = rng.random((3, 2000, 252))
    rows = []
    for p in (0.48, 0.55):
        for shared in (False, True):
            raw = (x < p).astype(float) + ((x if shared else y) < p).astype(float) - 1
            for tail in (False, True):
                r = np.where(z < 0.01, -5.0, raw) if tail else raw
                for bias in (-0.05, 0.0, 0.05):
                    estimate = round(p + bias, 2)
                    full = round(max(0.0, 2 * estimate - 1), 10)
                    sizes = {
                        "cash": 0.0,
                        "fixed": 0.05,
                        "full": full,
                        "half": full / 2,
                        "constrained": bounded(estimate),
                    }
                    rows.append(
                        dict(
                            p=p,
                            shared=shared,
                            tail=tail,
                            bias=bias,
                            metrics={
                                k: paths(r, f, k == "constrained")
                                for k, f in sizes.items()
                            },
                        )
                    )
    return dict(
        seed=4004, paths=2000, periods=252, execution_allowed=False, scenarios=rows
    )
