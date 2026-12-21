"""Reference subproblem for the existing synthetic policy only."""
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
