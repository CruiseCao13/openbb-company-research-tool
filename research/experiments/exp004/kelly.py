"""Synthetic IID binary opportunities only. Never accepts securities or emits orders."""

import numpy as np
from research.risk.binary import ALPHA, FLOOR, LAMBDA, bounded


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
