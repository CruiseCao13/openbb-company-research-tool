"""Six offline comparisons at one information cutoff. No investable recommendation."""
from datetime import date
from hashlib import sha256
import json
from math import fsum, isclose, log1p, sqrt
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from research.core.evidence import UNIMPLEMENTED_GATES
from research.execution import funding, mark
from research.panel.integrity.choices import BUDGET, CAP
from research.risk import assess_risk

POLICY = "conditional-review-v1"
ACTIONS = ("buy", "hold", "reduce", "sell", "wait", "market")
Fraction = Annotated[float, Field(ge=0, le=1)]
Return = Annotated[float, Field(ge=-1)]
Text = Annotated[str, Field(min_length=1, pattern=r"\S")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Scenario(Strict):
    name: Text
    probability: float = Field(gt=0, le=1)
    returns: dict[Text, Return]
    cash: Return


class Case(Strict):
    as_of: str
    horizon_end: str
    issue: Text
    benchmark: Text
    cik: str = Field(pattern=r"^\d{10}$")
    accession: Text
    price: float = Field(gt=0)
    market_condition: Text
    current: dict[Text, Fraction]
    add_weight: float = Field(gt=0, le=1)
    reduce_fraction: float = Field(gt=0, lt=1)
    one_way_bps: float = Field(ge=0, lt=10000)
    participation_cap: float = Field(gt=0, le=1)
    median_dollar_volume: dict[Text, float]
    history_source: Text
    assumptions_source: Text
    observed_on: str
    sessions: list[str] = Field(min_length=126)
    daily_returns: dict[Text, list[Return]]
    budgets: dict
    stress: dict[Text, dict[Text, Return]]
    uncertainty_margin: float = Field(ge=0, lt=1)
    previous_target: dict[Text, Fraction] | None = None
    edge: dict | None = None
    scenarios: list[Scenario] = Field(min_length=2)
    probability_radius: Fraction

    @model_validator(mode="after")
    def consistent(self):
        if not (date.fromisoformat(self.observed_on) < date.fromisoformat(self.as_of)
                < date.fromisoformat(self.horizon_end)) or self.observed_on != self.sessions[-1]:
            raise ValueError("inconsistent information cutoff")
        if self.issue == self.benchmark or not {self.issue, self.benchmark} <= self.current.keys():
            raise ValueError("distinct stock and market sleeve required")
        if fsum(self.current.values()) > 1 or self.market_condition not in self.stress:
            raise ValueError("unfunded book or missing regime stress")
        maps = [self.daily_returns, self.median_dollar_volume, *(s.returns for s in self.scenarios)]
        if any(m.keys() != self.current.keys() for m in maps) or min(self.median_dollar_volume.values()) <= 0:
            raise ValueError("missing liquidity or inconsistent scenario IDs")
        if len({s.name for s in self.scenarios}) != len(self.scenarios) or not isclose(
            fsum(s.probability for s in self.scenarios), 1., abs_tol=1e-12, rel_tol=0.
        ):
            raise ValueError("one common distribution required")
        return self


def _weights(case, name):
    w = case.current.copy()
    if name == "buy":
        w[case.issue] += case.add_weight
    if name == "market":
        w[case.benchmark] += case.add_weight
    if name == "reduce":
        w[case.issue] *= 1 - case.reduce_fraction
    if name == "sell":
        w[case.issue] = 0.
    # Waiting never liquidates an existing position. Hold and wait can coincide.
    return w


def _distribution(case, weights, ledger):
    rows = [(s.name, s.probability, mark(weights, ledger, s.returns, s.cash))
            for s in case.scenarios]
    avg = fsum(p * net for _, p, net in rows)
    floor = min(net for _, _, net in rows)
    ceiling = max(net for _, _, net in rows)
    # For total variation radius d, the mean moves by at most d times range.
    width = (ceiling - floor) * case.probability_radius
    ruin = floor <= -1
    return dict(
        scenario_returns={k: net for k, _, net in rows},
        expected_return=avg,
        expected_log_utility=None if ruin else fsum(p * log1p(net) for _, p, net in rows),
        log_utility_unbounded_below=ruin,
        assumed_loss_mass=fsum(p for _, p, net in rows if net < 0),
        mean_loss_below_principal=fsum(p * max(0., -net) for _, p, net in rows),
        worst_loss=max(0., -floor),
        scenario_sd=sqrt(fsum(p * (net - avg) ** 2 for _, p, net in rows)),
        mean_sensitivity=[max(floor, avg - width), min(ceiling, avg + width)],
    )


def _risk(case, current, proposed, budgets, **extra):
    return assess_risk(
        as_of=case.as_of, sessions=case.sessions, daily_returns=case.daily_returns,
        current=current, proposed=proposed, budgets=budgets,
        stress=case.stress, uncertainty_margin=case.uncertainty_margin, **extra,
    )


def _alternative(case, name, base, evidence):
    target = _weights(case, name)
    blockers = list(base["vetoes"]) + list(evidence["blockers"]) + list(UNIMPLEMENTED_GATES)
    support, against = [], []
    row = dict(weights=target, vetoes=blockers, support=support, against=against,
               expected_return=None, expected_log_utility=None, market_gap=None,
               opportunity_cost=None, loss_vs_wait=None, post_cost_risk=None)
    if not case.current[case.issue] and name in ("sell", "hold", "reduce"):
        blockers.append("no_position")
        return row
    try:
        ledger = funding(case.current, target, case.one_way_bps)
    except ValueError:
        blockers.append("unfunded_including_cost")
        return row
    row.update(funding=ledger, **_distribution(case, target, ledger))
    if row["log_utility_unbounded_below"]:
        blockers.append("scenario_ruin")
    if name == "buy":
        support.extend(evidence["for_ownership"])
        against.extend(evidence["against_ownership"])
    elif name in ("sell", "reduce"):
        support.extend(evidence["against_ownership"])
        against.extend(evidence["for_ownership"])
    elif name == "hold":
        support.extend(evidence["for_ownership"])
        against.extend(evidence["against_ownership"])
    if any(target[k] > case.current[k] for k in target):
        blockers.append("independent_security_edge_unverified")
    if base["current"] is None:
        blockers.append("unusable_risk_inputs")
        return row

    # The independent veto sees the remaining capital after costs. Current
    # drift was reviewed once, before the counterfactual, at the actual NAV.
    b = case.budgets.copy()
    nav = b["nav_usd"]
    participation = {k: abs(target[k] - case.current[k]) * nav / case.median_dollar_volume[k]
                     for k in target}
    row["assumed_participation"] = participation
    blockers.extend("participation:" + k for k, x in participation.items() if x > case.participation_cap)
    cost = ledger["assumed_cost"]
    b["nav_usd"] = nav * (1 - cost)
    b["current_drawdown"] = 1 - (1 - b["current_drawdown"]) * (1 - cost)
    remaining = b["loss_capacity_usd"] - nav * cost
    if remaining < 0:
        blockers.append("cost_exceeds_loss_capacity")
    b["loss_capacity_usd"] = max(0., remaining)
    post = ledger["post_cost_weights"]
    screen = _risk(case, post, post, b)
    row["post_cost_risk"] = screen["proposed"]
    row["budget_scale_ceiling"] = screen["max_scale"]
    blockers.extend("after_cost:" + x for x in screen["vetoes"] if not x.startswith("current:"))
    if screen["proposed"] is not None:
        # Standalone loss, stress and joint limits are budgets on the initial
        # capital. Include known cost when translating the remaining headroom.
        r = screen["proposed"]
        for measure in ("joint_es", "bound_es"):
            if cost + (1 - cost) * max(0., r[measure]) > case.budgets["max_" + measure]:
                blockers.append("all_in:" + measure)
        if cost + (1 - cost) * max(r["stress_loss"].values()) > case.budgets["max_stress_loss"]:
            blockers.append("all_in:stress")
        for k, es in r["weighted_standalone_es"].items():
            own_cost = abs(target[k] - case.current[k]) * case.one_way_bps / 10000
            if own_cost + (1 - cost) * es > case.budgets["max_es_contribution"][k]:
                blockers.append("all_in:contribution:" + k)
    return row


def compare(case: Case, evidence: dict):
    """Compare assumptions. Never maximize over the realized path or choose an order."""
    # Caller constraints can tighten the archived single-stock limits only.
    budgets = case.budgets.copy()
    for key, limit in (("max_weight", CAP), ("max_es_contribution", BUDGET)):
        if not isinstance(budgets.get(key), dict):
            raise ValueError("missing issuer limits")
        caps = budgets[key].copy()
        if isinstance(caps[case.issue], bool) or not 0 <= caps[case.issue] <= 1:
            raise ValueError("invalid issuer limit")
        caps[case.issue] = min(limit, caps[case.issue])
        budgets[key] = caps
    case = case.model_copy(update={"budgets": budgets})
    base = _risk(case, case.current, case.current, case.budgets,
                 edge=case.edge, previous_target=case.previous_target)
    rows = {name: _alternative(case, name, base, evidence) for name in ACTIONS}
    wait = rows["wait"]["expected_return"]
    market = rows["market"]["expected_return"]
    for name, row in rows.items():
        value = row["expected_return"]
        if value is None:
            continue
        row["loss_vs_wait"] = wait - value
        if market is not None:
            row["market_gap"] = market - value
            row["opportunity_cost"] = max(0., market - value)
        if name != "wait":
            if value > wait:
                row["support"].append("assumed_mean_above_wait")
            elif value < wait:
                row["against"].append("assumed_mean_below_wait")
            if row["worst_loss"] < rows["wait"]["worst_loss"]:
                row["support"].append("smaller_stressed_loss_than_wait")
            elif row["worst_loss"] > rows["wait"]["worst_loss"]:
                row["against"].append("larger_stressed_loss_than_wait")
        else:
            row["support"].append("no_incremental_turnover")
            if market is not None and market > wait:
                row["against"].append("market_alternative_has_higher_assumed_mean")
        row["vetoes"] = sorted(set(row["vetoes"]))
    payload = dict(case=case.model_dump(), evidence=evidence)
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return dict(
        policy=POLICY, status="UNVERIFIED", action="NO_ACTION", execution_allowed=False,
        input_sha256=sha256(canonical.encode()).hexdigest(), as_of=case.as_of,
        horizon_end=case.horizon_end, assets=sorted(case.current), evidence=evidence,
        enforced_issue_limits={k: budgets[k][case.issue] for k in ("max_weight", "max_es_contribution")},
        assumption_origin=case.assumptions_source, history_origin=case.history_source,
        scenario_weights={s.name: s.probability for s in case.scenarios},
        probability_basis="subjective scenarios, uncalibrated", condition=case.market_condition,
        current_review=base, alternatives=rows, blockers=sorted(set([
            *base["vetoes"], *evidence["blockers"], *UNIMPLEMENTED_GATES,
        ])),
        reconsider_when=["reconcile independent feeds and settlements", "refresh dated statements and valuations",
                         "observe executable costs and validate prospective incremental value",
                         "reassess joint stress, liquidity and cash limits after any NAV movement"],
    )
