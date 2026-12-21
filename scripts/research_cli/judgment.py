"""Conditional portfolio preferences over comparable, funded books only."""
import math

ACTIONS = ("buy", "hold", "reduce", "sell", "wait", "market")


def judge(record, radius):
    """Lower bound for each *paired* log utility difference in a TV ball.

    A shift of r mass costs at most r times the range of paired differences.
    This certificate is sufficient, not necessary. Shared paths matter.
    """
    arms = record["alternatives"]
    p = record["scenario_weights"]
    if set(arms) != set(ACTIONS) or len(p) < 2 or not 0 <= radius <= 1 or not (
        all(math.isfinite(x) and x >= 0 for x in p.values())
        and math.isclose(sum(p.values()), 1.0)
    ):
        return dict(state="INSUFFICIENT", reason="invalid_comparison")
    usable = {}
    for name in ACTIONS:
        arm = arms[name]
        if arm["hard_vetoes"]:
            continue
        net = arm.get("scenario_returns", {})
        funding = arm.get("funding") or {}
        risk = arm.get("all_in_loss") or {}
        if (set(net) != set(p) or not all(math.isfinite(x) and x > -1 for x in net.values())
                or not funding.get("residual_cash", -1) >= 0
                or not math.isfinite(risk.get("joint_es", math.nan))
                or not risk.get("stress_loss") or not arm.get("budget_usage")
                or not all(math.isfinite(v) for v in risk["stress_loss"].values())
                or any(not 0 <= v["used"] <= v["reserved_limit"]
                       for v in arm["budget_usage"].values())):
            return dict(state="INSUFFICIENT", reason="incomplete_risk_or_funding")
        u = {k: math.log1p(net[k]) for k in p}
        actual = sum(p[k] * u[k] for k in p)
        if arm.get("expected_log_utility") is None or not math.isclose(
            actual, arm["expected_log_utility"], abs_tol=1e-12
        ):
            return dict(state="INSUFFICIENT", reason="utility_mismatch")
        usable[name] = u
    if not usable:
        return dict(state="ALL_BLOCKED", eligible=[])
    best = max(usable, key=lambda n: arms[n]["expected_log_utility"])
    same, bounds = [], {}
    for name in usable:
        if arms[name]["weights"] == arms[best]["weights"] and usable[name] == usable[best]:
            same.append(name)
            continue
        gap = {k: usable[best][k] - usable[name][k] for k in p}
        bounds[name] = sum(p[k] * gap[k] for k in p) - radius * (max(gap.values()) - min(gap.values()))
    robust = all(x > 1e-12 for x in bounds.values())
    return dict(state="CONDITIONAL" if robust else "ABSTAIN", eligible=list(usable),
                preference=same if robust else [], nominal=same, lower_log_gaps=bounds,
                probability_radius=radius, reason="only_feasible_book" if not bounds else
                "robust_paired_utility" if robust else "ranking_sensitive_to_block_weights")
