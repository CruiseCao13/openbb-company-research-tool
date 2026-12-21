"""Reverse valuation. Bracketed roots require the valuation extra."""
import numpy as np

from .finance import dcf


def implied_growth(cash, market_cap, discount, terminal=0.025, *, years=5):
    """Solve for constant growth with matched cash flow, target claim and discount basis."""
    if (
        not np.isfinite([cash, market_cap, discount, terminal]).all()
        or market_cap <= 0
        or discount <= terminal
    ):
        raise ValueError("bad valuation inputs")
    if cash <= 0:
        return None

    from scipy.optimize import brentq

    def gap(g):
        pv, _ = dcf(cash, g, discount, terminal, years=years)
        return pv - market_cap

    return float(brentq(gap, -0.99, 3.0)) if gap(-0.99) <= 0 <= gap(3.0) else None
