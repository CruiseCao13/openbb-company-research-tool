"""New synthetic review checks only. No provider data, study runs or trading."""
import exchange_calendars as xc
import pytest
from pydantic import ValidationError

from research.decision.review import Case, MARKET_PROXY, compare
from research.execution import funding, mark
from research.risk import assess_risk


@pytest.fixture
def inputs():
    cal = xc.get_calendar("XNYS", start="2021-01-04", end="2021-09-01")
    sessions = [x.date().isoformat() for x in cal.sessions[:-1]]
    signs = [1 if i % 2 else -1 for i in range(len(sessions))]
    return dict(
        as_of="2021-09-01", horizon_end="2021-10-01", observed_on="2021-08-31",
        issue="A", benchmark="B", cik="0000000001", accession="mock", price=10.,
        market_condition="gap", current={"A": .30, "B": .10},
        add_weight=.1, reduce_fraction=.5, one_way_bps=10., participation_cap=.1,
        median_dollar_volume={"A": 1e6, "B": 2e6},
        history_source="synthetic", assumptions_source="synthetic",
        sessions=sessions, daily_returns={"A": [.015*x for x in signs], "B": [.008*x for x in signs]},
        budgets=dict(max_weight={"A": .25, "B": .5}, max_es_contribution={"A": .005, "B": .01},
                     max_gross=.80, max_joint_es=.015, max_bound_es=.020, max_stress_loss=.15,
                     max_drawdown=.25, current_drawdown=.05, nav_usd=1e5,
                     cash_reserve_usd=1e4, obligations_usd=5000., loss_capacity_usd=20000.),
        stress={"gap": {"A": -.2, "B": -.1}, "illiquidity": {"A": -.12, "B": -.03}},
        uncertainty_margin=0., probability_radius=.1,
        scenarios=[dict(name="up", probability=.6, returns={"A": .12, "B": .08}, cash=.01),
                   dict(name="down", probability=.4, returns={"A": -.20, "B": -.1}, cash=.01)],
    )


def record(inputs, **override):
    evidence = dict(blockers=["missing_valuation"], auxiliary=["H2:unavailable"],
                    for_ownership=["positive_cash_flow"], against_ownership=["debt"])
    return compare(Case.model_validate(inputs), {**evidence, **override})


def review(inputs, proposed):
    keys = ("as_of", "sessions", "daily_returns", "current", "budgets", "stress",
            "uncertainty_margin", "previous_target")
    return assess_risk(**{k: inputs[k] for k in keys if k in inputs}, proposed=proposed)


def test_paid_from_cash_and_net_payoff():
    target = {"A": .2, "B": .3}
    ledger = funding({"A": .4, "B": .1}, target, 25.)
    assert ledger["turnover"] == pytest.approx(.4)
    assert ledger["assumed_cost"] == pytest.approx(.001)
    assert ledger["residual_cash"] == pytest.approx(.499)
    assert ledger["post_cost_weights"]["B"] == pytest.approx(.3 / .999)
    actual = mark(target, ledger, {"A": -.2, "B": .1}, .02)
    assert actual == pytest.approx(-.04 + .03 + .499 * .02 - .001)
    with pytest.raises(ValueError):
        funding({"A": 0.}, {"A": 1.}, 1.)


def test_existing_breach_does_not_disqualify_risk_cuts(inputs):
    out = record(inputs)
    rows = out["alternatives"]
    assert out["action"] == "NO_ACTION" and out["execution_allowed"] is False
    assert out["current_review"]["current"]["hard_breaches"] == ["weight:A"]
    for name in ("reduce", "sell"):
        row = rows[name]
        assert row["review_status"] == "RISK_REDUCTION"
        assert row["hard_vetoes"] == []
        assert {"current:weight:A", "H2:unavailable", "missing_valuation"} <= set(row["advisories"])
        assert "execution_disabled" in row["vetoes"]
        assert "missing_valuation" in row["execution_blockers"]
        assert "debt" in row["support"]
    assert "missing_valuation" in rows["buy"]["hard_vetoes"]
    assert "independent_security_edge_unverified" in rows["market"]["hard_vetoes"]
    assert all("H2:unavailable" not in row["vetoes"] for row in rows.values())
    hold, wait = rows["hold"], rows["wait"]
    assert hold["review_status"] == wait["review_status"] == "BLOCKED"
    assert hold["scenario_returns"] == wait["scenario_returns"]
    assert "no_incremental_turnover" in wait["support"] and "positive_cash_flow" in hold["support"]


def test_downside_and_counterfactual_are_after_cost(inputs):
    rows = record(inputs)["alternatives"]
    row = rows["sell"]
    down = -.01 + .8997 * .01 - .0003
    up = .008 + .8997 * .01 - .0003
    assert row["assumed_loss_mass"] == pytest.approx(.4)
    assert row["mean_loss_below_principal"] == pytest.approx(-.4 * down)
    assert row["worst_loss"] == pytest.approx(-down)
    assert row["expected_return"] == pytest.approx(.4 * down + .6 * up)
    assert row["loss_vs_wait"] == pytest.approx(rows["wait"]["expected_return"] - row["expected_return"])
    assert row["market_gap"] == pytest.approx(rows["market"]["expected_return"] - row["expected_return"])
    assert row["opportunity_cost"] == max(row["market_gap"], 0.)
    assert row["post_cost_risk"]["budget_counts"]["checked"] == 13
    assert row["budget_counts"] == {"checked": 21, "hard_breaches": 0, "reserve_breaches": 0}
    assert row["budget_usage"]["all_in:stress:gap"]["used"] == pytest.approx(.0103)
    assert row["all_in_loss"]["bound_es"] == pytest.approx(.0011)
    assert row["budget_usage"]["participation:A"]["used"] == pytest.approx(.03)


def test_ruin_not_finite_log_utility(inputs):
    inputs["scenarios"][1].update(returns={"A": -1., "B": -1.}, cash=-1.)
    row = record(inputs)["alternatives"]["wait"]
    assert row["expected_log_utility"] is None
    assert row["log_utility_unbounded_below"] and "scenario_ruin" in row["hard_vetoes"]


def test_cost_alone_consumes_standalone_budget_and_capacity(inputs):
    inputs["one_way_bps"] = 200.
    inputs["budgets"]["loss_capacity_usd"] = 550.
    row = record(inputs)["alternatives"]["sell"]
    assert row["post_cost_risk"]["weighted_standalone_es"]["A"] == 0.
    assert row["all_in_loss"]["weighted_standalone_es"]["A"] == pytest.approx(.006)
    assert {"all_in:contribution:A", "cost_exceeds_loss_capacity"} <= set(row["hard_vetoes"])
    assert row["review_status"] == "BLOCKED"


def test_untouched_sleeve_overweight_and_sale_illiquidity(inputs):
    inputs["budgets"]["max_weight"]["B"] = .10
    inputs["participation_cap"] = .02
    row = record(inputs)["alternatives"]["sell"]
    assert row["post_cost_risk"]["gross"] == pytest.approx(.10 / .9997)
    assert {"participation:A", "after_cost:proposed:weight:B"} <= set(row["hard_vetoes"])
    assert row["budget_counts"]["hard_breaches"] == 2


def test_dropping_a_hedge_is_not_automatically_lower_risk(inputs):
    inputs["current"] = {"A": .1, "B": .2}
    inputs["daily_returns"]["B"] = [-v for v in inputs["daily_returns"]["A"]]
    out = record(inputs)
    row = out["alternatives"]["sell"]
    assert row["all_in_loss"]["joint_es"] > out["current_review"]["current"]["joint_es"]
    assert row["review_status"] == "EXPOSURE_REDUCTION"
    assert "downside_reduction_unconfirmed" in row["advisories"]


def test_inverse_budget_buffer_and_drift(inputs):
    inputs["previous_target"] = {"A": .25, "B": .10}
    inputs["daily_returns"]["A"][-1] = .10
    inputs["daily_returns"]["B"][-1] = 0.
    inputs["current"] = {"A": .275 / 1.025, "B": .10 / 1.025}
    inputs["uncertainty_margin"] = .1
    result = review(inputs, {"A": .24, "B": inputs["current"]["B"]})
    assert result["breach_origin"] == "consistent_with_passive_drift"
    assert result["proposed"]["hard_breaches"] == []
    assert result["proposed"]["reserve_breaches"] == ["weight:A"]
    assert result["max_scale"] == pytest.approx(.225 / .24)
    assert result["corrected_weights"]["A"] == pytest.approx(.225)
    assert result["review_status"] == "BLOCKED"
    # Restoring B to its old target is a purchase, even if gross goes down.
    mixed = review(inputs, {"A": .15, "B": .1})
    assert "independent_security_edge_unverified" in mixed["hard_vetoes"]
    reduced = review(inputs, {"A": .15, "B": inputs["current"]["B"]})
    assert reduced["review_status"] == "RISK_REDUCTION"
    assert reduced["vetoes"] == ["execution_disabled"]
    assert reduced["action"] == "NO_ACTION"


def test_cash_floor_and_drawdown_recomputed_after_costs(inputs):
    inputs["budgets"].update(cash_reserve_usd=85000., max_drawdown=.0502)
    row = record(inputs)["alternatives"]["sell"]
    assert {"after_cost:drawdown_limit_reached", "after_cost:proposed:cash_floor"} <= set(row["hard_vetoes"])


def test_zero_position_missing_market_funding_and_tightened_limits(inputs):
    inputs["current"] = {"A": 0., "B": .4}
    inputs["add_weight"] = .6
    inputs["budgets"]["max_weight"]["A"] = .5
    inputs["budgets"]["max_es_contribution"]["A"] = .003
    out = record(inputs)
    assert out["enforced_issue_limits"] == {"max_weight": .25, "max_es_contribution": .003}
    rows = out["alternatives"]
    for key in ("hold", "sell", "reduce"):
        assert "no_position" in rows[key]["hard_vetoes"]
    assert "unfunded_including_cost" in rows["market"]["hard_vetoes"]
    assert rows["wait"]["opportunity_cost"] is None


def test_only_market_factor_can_lack_liquidity(inputs):
    inputs["median_dollar_volume"]["B"] = None
    with pytest.raises(ValidationError):
        record(inputs)
    inputs["benchmark"] = MARKET_PROXY
    for row in [inputs["current"], inputs["daily_returns"], inputs["median_dollar_volume"],
                inputs["budgets"]["max_weight"], inputs["budgets"]["max_es_contribution"],
                *inputs["stress"].values(), *(s["returns"] for s in inputs["scenarios"])]:
        row[MARKET_PROXY] = row.pop("B")
    rows = record(inputs)["alternatives"]
    assert "nontradable_market_proxy" in rows["market"]["execution_blockers"]
    assert "nontradable_market_proxy" not in rows["wait"]["advisories"]
    assert rows["market"]["expected_return"] is not None
    assert rows["market"]["budget_counts"]["checked"] == 20
    assert MARKET_PROXY not in rows["market"]["assumed_participation"]


def test_missing_session_and_post_cutoff_evidence(inputs):
    with pytest.raises(ValueError, match="unavailable"):
        record(inputs, filing_available_from="2021-09-01")
    with pytest.raises(ValueError, match="mismatch"):
        record(inputs, observed_on="2021-08-30")
    inputs["sessions"].pop(1)
    for values in inputs["daily_returns"].values():
        values.pop(1)
    row = record(inputs)["alternatives"]["sell"]
    assert "missing_stale_or_future_sessions" in row["hard_vetoes"]
    assert row["post_cost_risk"] is None


def test_missing_shock_or_invalid_drawdown_is_not_reviewable(inputs):
    inputs["stress"].pop("illiquidity")
    assert "required_stress_scenarios" in review(inputs, inputs["current"])["hard_vetoes"]
    inputs["budgets"]["current_drawdown"] = True
    assert "invalid:budgets.current_drawdown" in review(inputs, inputs["current"])["hard_vetoes"]
