"""Deterministic negative risk screen on a single common, marked portfolio NAV.

This generalizes EXP-004's proportional risk budget to named securities, different
personal limits and explicit shocks. Its fixed three-name Window and Book are
unsuitable here. No fills, cost deductions, instrument selection or rebalancing
are performed. Frozen studies and core.finance.veto retain their original APIs.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Annotated

import exchange_calendars as xc
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from research.core.finance import tail_loss

from .edge import compare_binary

EPS = 1e-10  # Historical portfolio limit slack, not a general metric tolerance.
POLICY_VERSION = "portfolio-veto-v2"
Fraction = Annotated[float, Field(ge=0, le=1)]
Exposure = dict[str, Fraction]


class _Block(ValueError):
    """Only internally defined reason codes may enter shared diagnostics."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class _Budgets(_Strict):
    max_weight: Exposure
    max_es_contribution: Exposure
    max_gross: Fraction
    max_joint_es: Fraction
    max_bound_es: Fraction
    max_stress_loss: Fraction
    max_drawdown: Fraction
    current_drawdown: float = Field(ge=0, lt=1)
    nav_usd: float = Field(gt=0)
    cash_reserve_usd: float = Field(ge=0)
    obligations_usd: float = Field(ge=0)
    loss_capacity_usd: float = Field(ge=0)


class _Snapshot(_Strict):
    as_of: str
    sessions: Sequence[str] = Field(min_length=126)
    daily_returns: dict[str, Sequence[float]]
    current: Exposure
    proposed: Exposure
    previous_target: Exposure | None
    budgets: _Budgets
    stress: dict[str, dict[str, float]]
    uncertainty_margin: float = Field(ge=0, lt=1)


def budget_counts(usage):
    """Count each comparison once. The buffer and hard-limit failures are disjoint."""
    return {
        "checked": len(usage),
        "hard_breaches": sum(x["used"] > x["limit"] for x in usage.values()),
        "reserve_breaches": sum(
            x["reserved_limit"] < x["used"] <= x["limit"] for x in usage.values()
        ),
    }


def reduction_review(before, after):
    """Both loss maps must be in the same units, including any known costs.

    Removing a hedge can reduce nominal gross while increasing joint losses.
    Only weak improvement everywhere and strict improvement somewhere qualifies.
    """
    def downside(metrics):
        return [max(0.0, metrics["joint_es"]), metrics["bound_es"],
                *(metrics["stress_loss"][k] for k in sorted(before["stress_loss"]))]

    old, new = downside(before), downside(after)
    if all(y <= x for x, y in zip(old, new, strict=True)) and any(
        y < x for x, y in zip(old, new, strict=True)
    ):
        return "RISK_REDUCTION"
    return "EXPOSURE_REDUCTION"


def _history(s):
    try:
        day = date.fromisoformat(s.as_of)
        first = date.fromisoformat(s.sessions[0])
    except ValueError as exc:
        raise _Block("invalid_dates") from exc
    if first >= day or day.isoformat() != s.as_of:
        raise _Block("invalid_as_of")
    try:
        calendar = xc.get_calendar("XNYS", start=first, end=day)
    except (ValueError, TypeError, ArithmeticError, IndexError, KeyError) as exc:
        raise _Block("calendar_unavailable") from exc
    expected = [d.date().isoformat() for d in calendar.sessions if first <= d.date() < day]
    if list(s.sessions) != expected:
        raise _Block("missing_stale_or_future_sessions")
    names = sorted(s.daily_returns)
    if not names or any(not n.strip() or n != n.strip() for n in names):
        raise _Block("security_ids")
    if not {"gap", "illiquidity"} <= s.stress.keys() or any(not k.strip() for k in s.stress):
        raise _Block("required_stress_scenarios")
    exposures = [s.current, s.proposed, s.budgets.max_weight, s.budgets.max_es_contribution]
    if s.previous_target is not None:
        exposures.append(s.previous_target)
    if any(sorted(m) != names for m in [*exposures, *s.stress.values()]):
        raise _Block("unmatched_securities")
    if any(len(r) != len(expected) for r in s.daily_returns.values()):
        raise _Block("misaligned_daily_returns")
    returns = np.column_stack([s.daily_returns[n] for n in names])
    if np.any(returns <= -1):
        raise _Block("invalid_or_extinguished_security")
    shocks = {key: np.array([row[n] for n in names]) for key, row in s.stress.items()}
    for key, scenario in shocks.items():
        if np.any(scenario < -1) or (key in ("gap", "illiquidity") and np.any(scenario >= 0)):
            raise _Block("invalid_stress_returns")
    return names, returns, shocks


def _review(s):
    names, r, shocks = _history(s)
    b = s.budgets
    unit_es = np.array([tail_loss(x)[1] for x in r.T])
    if np.any(unit_es <= 0):
        raise _Block("nonpositive_individual_tail_estimate")
    required = b.cash_reserve_usd + b.obligations_usd
    if not np.isfinite(required):
        raise _Block("invalid_cash_requirements")
    cash_limit = max(0.0, 1 - required / b.nav_usd)
    capacity = min(1.0, b.loss_capacity_usd / b.nav_usd)
    # A loss L from today's NAV produces drawdown d + (1-d)*L from the peak.
    headroom = max(0.0, (b.max_drawdown - b.current_drawdown) / (1 - b.current_drawdown))

    def vector(w):
        return np.array([w[n] for n in names])

    def named(values):
        return dict(zip(names, map(float, values), strict=True))

    def measure(w):
        gross = float(w.sum())
        joint = tail_loss(r @ w)[1]
        contributions = w * unit_es
        bound = float(contributions.sum())
        losses = {k: max(0.0, -float(x @ w)) for k, x in shocks.items()}
        worst = max(losses.values())
        if not np.isfinite([gross, joint, bound, worst]).all() or joint > bound + EPS:
            raise _Block("inconsistent_tail_risk")
        # Each risk measure is homogeneous along this long-only weight ray.
        # Personal loss and drawdown limits apply to both ES and named stresses.
        usage = [
            ("unlevered", gross, 1.0),
            ("gross", gross, b.max_gross),
            ("cash_floor", gross, cash_limit),
            ("joint_es", max(0.0, joint), b.max_joint_es),
            ("bound_es", bound, b.max_bound_es),
            ("loss_capacity", max(bound, worst), capacity),
            ("drawdown_headroom", max(bound, worst), headroom),
        ]
        for i, name in enumerate(names):
            usage.append((f"weight:{name}", float(w[i]), b.max_weight[name]))
            usage.append((f"es_contribution:{name}", float(contributions[i]), b.max_es_contribution[name]))
        usage.extend((f"stress:{k}", v, b.max_stress_loss) for k, v in sorted(losses.items()))
        reserve = 1 - s.uncertainty_margin
        scale = min([1.0] + [reserve * cap / used for _, used, cap in usage if used > 0])
        details = {k: {"used": used, "limit": cap, "reserved_limit": cap * reserve}
                   for k, used, cap in usage}
        return {
            "gross": gross,
            "cash": 1 - gross,
            "joint_es": joint,
            "bound_es": bound,
            "weighted_standalone_es": named(contributions),
            "stress_loss": losses,
            "budget_usage": details,
            "budget_counts": budget_counts(details),
            "hard_breaches": [k for k, used, cap in usage if used > cap],
            "reserve_breaches": [k for k, used, cap in usage if cap * reserve < used <= cap],
            "max_scale": scale,
        }

    current, proposed = vector(s.current), vector(s.proposed)
    before, after = measure(current), measure(proposed)
    hard = []
    advisories = [f"current:{key}" for key in before["hard_breaches"]]
    advisories.extend(f"current:reserve:{key}" for key in before["reserve_breaches"])
    if required > b.nav_usd:
        hard.append("cash_requirements_exceed_nav")
    if b.current_drawdown >= b.max_drawdown:
        hard.append("drawdown_limit_reached")
    change = "NO_CHANGE"
    if np.any(proposed > current):
        # No binary experiment can attest a security-specific edge.
        change = "EXPOSURE_INCREASE"
        hard.append("independent_security_edge_unverified")
    elif np.any(proposed < current):
        change = reduction_review(before, after)
        if change == "EXPOSURE_REDUCTION":
            advisories.append("downside_reduction_unconfirmed")
    # A pre-existing breach is a reason to examine reductions. Reapplying
    # the proposed limits catches every unresolved breach, including on a hold.
    hard.extend(f"proposed:{key}" for key in after["hard_breaches"])
    hard.extend(f"proposed:reserve:{key}" for key in after["reserve_breaches"])

    drift = "no_current_breach"
    if before["hard_breaches"]:
        drift = "origin_unresolved"
        if s.previous_target is not None:
            prior = vector(s.previous_target)
            if not measure(prior)["hard_breaches"]:
                marked = prior * (1 + r[-1]) / (1 + prior @ r[-1])
                if np.allclose(marked, current, atol=EPS, rtol=0):
                    drift = "consistent_with_passive_drift"
    # Mechanical downward-only diagnostic from current holdings. Never open a
    # new position or infer selling capacity from a simulated target.
    reduced = current * before["max_scale"]
    residual = measure(reduced)
    correction = named(reduced)
    if residual["hard_breaches"] or required > b.nav_usd or b.current_drawdown > b.max_drawdown:
        correction = None
        advisories.append("correction_infeasible_or_unresolved")
    return {
        "vetoes": ["execution_disabled", *hard],
        "hard_vetoes": hard,
        "advisories": advisories,
        "exposure_change": change,
        "review_status": "BLOCKED" if hard else change,
        "current": before,
        "proposed": after,
        "max_scale": after["max_scale"],
        "corrected_weights": correction,
        "breach_origin": drift,
        "daily_asset_es": named(unit_es),
        "drawdown_headroom": headroom,
        "cash_floor_usd": required,
    }


def assess_risk(
    *,
    as_of: str,
    sessions: Sequence[str],
    daily_returns: Mapping[str, Sequence[float]],
    current: Mapping[str, float],
    proposed: Mapping[str, float],
    budgets: Mapping[str, object],
    stress: Mapping[str, Mapping[str, float]],
    uncertainty_margin: float,
    edge: Mapping | None = None,
    previous_target: Mapping[str, float] | None = None,
) -> dict:
    """Review JSON-compatible inputs. All results are NO_ACTION, even with no breaches.

    Use the same stable share-class IDs in all asset maps, with explicit zeros.
    Supply at least 126 consecutive ISO XNYS sessions strictly before the ISO
    decision day as_of, through its latest completed session. daily_returns[id]
    holds matching simple daily total returns in fractions. Never fill a gap.
    The caller must establish provenance, point-in-time availability and action
    adjustments separately. A schedule and a hash cannot prove those properties.

    current and proposed are nonnegative weights of total portfolio NAV, with
    zero-return cash as residual. Optional previous_target is the weight map
    at the penultimate close. Drift assumes no subsequent flows or transactions
    and compares both snapshots against today's risk estimates and limits.
    Matching that path is not evidence that no trade occurred.

    Required budgets, without defaults:
      max_weight, max_es_contribution: per-ID fractions of total NAV. The latter
        caps weight times standalone ES, not a marginal joint ES contribution.
      max_gross, max_joint_es, max_bound_es, max_stress_loss: NAV fractions.
        ES is the mean loss over exactly the worst 5% daily probability mass.
        The conservative bound sums weighted standalone ES. Stress uses the
        loss on each joint scenario, floored at zero. Neither guarantees safety.
      current_drawdown, max_drawdown: positive loss fractions from peak NAV.
      nav_usd, cash_reserve_usd, obligations_usd, loss_capacity_usd: current
        capital, protected reserve, additional non-overlapping commitments
        and maximum tolerable loss, all in USD. Reserve and obligations must
        remain in portfolio cash. External emergency cash is excluded from NAV.
    stress must contain gap and illiquidity, each a complete map of adverse
    one-step returns in [-1, 0). Include liquidation discounts in illiquidity.
    Further scenarios may include offsetting gains. Costs and feasibility of
    any correction require separate checks.

    uncertainty_margin in [0,1) reduces target capacity without moving hard
    breach thresholds. max_scale in [0,1] is the budget-only proportional cap
    on proposed weights. corrected_weights applies the same inversion to current
    holdings. Neither is a permission to trade or a selected allocation.
    Optional edge follows BinaryEvidence. Its synthetic comparison never feeds
    either weight calculation. Without positive conservative edge it is null.
    """
    result = {
        "policy_version": POLICY_VERSION,
        "input_sha256": None,
        "action": "NO_ACTION",
        "vetoes": ["execution_disabled"],
        "hard_vetoes": [],
        "execution_blockers": ["execution_disabled"],
        "advisories": [],
        "review_status": "BLOCKED",
        "exposure_change": None,
        "current": None,
        "proposed": None,
        "max_scale": None,
        "corrected_weights": None,
        "kelly": None,
    }
    payload = {
        "as_of": as_of,
        "sessions": sessions,
        "daily_returns": daily_returns,
        "current": current,
        "proposed": proposed,
        "budgets": budgets,
        "stress": stress,
        "uncertainty_margin": uncertainty_margin,
        "previous_target": previous_target,
    }
    try:
        raw = json.dumps({**payload, "edge": edge}, allow_nan=False, sort_keys=True, separators=(",", ":"))
        result["input_sha256"] = hashlib.sha256(raw.encode()).hexdigest()
        snapshot = _Snapshot.model_validate(payload)
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            result.update(_review(snapshot))
    except ValidationError as exc:
        result["hard_vetoes"].extend(
            "invalid:" + ".".join(map(str, issue["loc"]))
            for issue in exc.errors(include_input=False)
        )
    except _Block as exc:
        result["hard_vetoes"].append(str(exc))
    except (ValueError, ArithmeticError, TypeError, KeyError, IndexError):
        result["hard_vetoes"].append("invalid_risk_snapshot")
    if result["current"] is None:
        result["vetoes"].extend(result["hard_vetoes"])
        return result
    if edge is not None:
        try:
            result["kelly"] = compare_binary(edge, date.fromisoformat(as_of))
            if result["kelly"] is None:
                result["advisories"].append("binary_edge_insufficient")
        except (ValueError, ArithmeticError, TypeError, RuntimeError):
            result["advisories"].append("invalid_binary_edge_evidence")
    return result
