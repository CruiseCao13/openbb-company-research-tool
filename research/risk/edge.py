"""Isolated comparison for the frozen EXP-004 synthetic binary payoff model."""

from datetime import date
from math import log1p

from pydantic import BaseModel, ConfigDict, Field
from scipy.stats import binomtest

from research.experiments.exp004.kelly import bounded


class BinaryEvidence(BaseModel):
    """Dated holdout counts refer to ordinary +/-1 trials excluding the -5 shock.

    The source digest identifies the caller's evidence. It does not authenticate
    the source, confirm IID sampling or independently certify an investing edge.
    """

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    training_end: str
    holdout_start: str
    holdout_end: str
    published: str
    wins: int = Field(ge=0)
    trials: int = Field(gt=0)
    probability_haircut: float = Field(ge=0, le=1)
    shock_probability: float = Field(ge=0, lt=1)
    fixed_fraction: float = Field(gt=0, lt=0.2)


def compare_binary(evidence, as_of):
    """Compare worst-case expected log growth per IID trial, without simulation."""
    e = BinaryEvidence.model_validate(evidence)
    start, first, last, disclosed = map(
        date.fromisoformat, (e.training_end, e.holdout_start, e.holdout_end, e.published)
    )
    if e.wins > e.trials or not start < first <= last <= disclosed < as_of:
        raise ValueError("invalid holdout or disclosure")
    estimate = e.wins / e.trials
    lower = binomtest(e.wins, e.trials, alternative="greater").proportion_ci(
        confidence_level=0.95, method="exact"
    ).low
    # A user-specified haircut cannot relax the one-sided sampling margin.
    epsilon = max(e.probability_haircut, estimate - float(lower))
    q = max(0.0, estimate - epsilon)
    shock = e.shock_probability
    if (1 - shock) * (2 * q - 1) - 5 * shock <= 0:
        return None
    fraction = bounded(estimate, epsilon=epsilon, shock=shock)
    if not 0 < fraction < 0.2:
        return None

    def growth(f):
        return (1 - shock) * (q * log1p(f) + (1 - q) * log1p(-f)) + shock * log1p(-5 * f)

    return {
        "scope": "EXP004_IID_BINARY_ONLY",
        "source_sha256": e.source_sha256,
        "ordinary_win_rate": estimate,
        "ordinary_win_lower95": float(lower),
        "stressed_win_rate": q,
        "shock_probability": shock,
        "fixed_fraction": e.fixed_fraction,
        "constrained_fraction": fraction,
        "expected_log_per_trial": {
            "cash": 0.0, "fixed": growth(e.fixed_fraction), "constrained": growth(fraction)
        },
    }
