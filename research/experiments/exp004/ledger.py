"""Fractional index counterfactuals. No order interface."""

import numpy as np
from scipy.optimize import brentq
from research.finance import tail_loss

FEE = 0.001
EPS = 1e-10
LIMIT = np.array([0.25, 0.75, 0.015, 0.015, 0.15])
KEYS = ("max_name", "gross", "joint", "bound", "stress")
STRESS = np.vstack([np.full(3, 0.2), np.eye(3) * 0.3 + 0.1])


class Window:
    def __init__(self, r):
        r = np.asarray(r, float)
        if r.shape != (126, 3) or not np.isfinite(r).all() or (r <= -1).any():
            raise ValueError("126 complete aligned sessions required")
        self.r = r
        self.individual = np.array([tail_loss(x)[1] for x in r.T])
        if (self.individual <= 0).any():
            raise ValueError("nonpositive tail estimate")

    def risk(self, w):
        w = np.asarray(w, float)
        if w.shape != (3,) or not np.isfinite(w).all() or min(w) < 0:
            raise ValueError("invalid exposure")
        return np.array(
            [
                max(w),
                sum(w),
                tail_loss(self.r @ w)[1],
                w @ self.individual,
                max(STRESS @ w),
            ]
        )

    def fit(self, w, *, reserve=0.0):
        # A buffer changes target thresholds, never hard risk limits.
        if isinstance(reserve, (bool, np.bool_)) or not np.isfinite(reserve) or not 0 <= reserve < 1:
            raise ValueError("risk reserve must be a fraction in [0, 1)")
        return w / max(1.0, max(self.risk(w) / (LIMIT * (1 - reserve))))

    def plans(self, eligible, *, reserve=0.0):
        a = self.fit(0.25 * np.asarray(eligible, float), reserve=reserve)
        b = self.fit(np.full(3, 0.25), reserve=reserve)
        result = {"active": a, "fixed_capped": b, "cash": np.zeros(3)}
        for idx, kind in [(1, "gross"), (2, "joint")]:
            x, y = self.risk(a)[idx], self.risk(b)[idx]
            if min(x, y) <= 0 and max(a) > 0:
                raise ValueError("benchmark undefined")
            common = min(x, y)
            result[kind + "_active"] = a * (common / x if x else 0)
            result[kind + "_basket"] = b * (common / y if y else 0)
            if (
                abs(
                    self.risk(result[kind + "_active"])[idx]
                    - self.risk(result[kind + "_basket"])[idx]
                )
                > EPS
            ):
                raise ArithmeticError("mismatched benchmark")
        return result


def breaches(metrics):
    if np.shape(metrics) != (5,) or not np.isfinite(metrics).all():
        raise ValueError("invalid risk vector")
    return [key for key, bad in zip(KEYS, metrics > LIMIT + EPS) if bad]


class Book:
    def __init__(self):
        self.cash = 100000.0
        self.units = np.zeros(3)

    def mark(self, price):
        p = np.asarray(price, float)
        if p.shape != (3,) or not np.isfinite(p).all() or min(p) <= 0:
            raise ValueError("invalid price")
        held = self.units * p
        nav = self.cash + sum(held)
        if not np.isfinite(nav) or nav <= 0:
            raise ValueError("invalid NAV")
        return nav, held / nav

    def reset(self, price, target, window):
        nav, old = self.mark(price)
        if breaches(window.risk(target)):
            raise ValueError("unsafe plan")

        def balance(v):
            return v + FEE * np.abs(v * target - nav * old).sum() - nav

        v = brentq(balance, 0.0, nav)
        units = v * target / price
        change = (units - self.units) * price
        volume = np.abs(change).sum()
        fee = FEE * volume
        cash = self.cash - change.sum() - fee
        post = cash + units @ price
        weights = units * price / post
        if (
            not np.isfinite(post)
            or cash < 0
            or abs(post - v) > 1e-7
            or max(abs(weights - target)) > EPS
            or breaches(window.risk(weights))
        ):
            raise ArithmeticError("unsafe fill, state unchanged")
        self.cash, self.units = cash, units
        return post, weights, volume, fee
