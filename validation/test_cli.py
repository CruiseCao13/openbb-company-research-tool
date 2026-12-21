"""Synthetic unit fixtures. Historical acceptance requires an explicit local opt-in."""
import json
import math
import os
from pathlib import Path
import subprocess
import sys

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/research_cli"))
from inputs import Blocked, Inputs
from judgment import ACTIONS, judge
from supplements import supplement
from company import scale


def book():
    # Artificial two-state return paths for testing the policy only.
    def arm(x, y, weight):
        return dict(scenario_returns=dict(up=x, down=y),
                    expected_log_utility=(math.log1p(x) + math.log1p(y)) / 2,
                    weights=dict(stock=weight), hard_vetoes=[], funding=dict(residual_cash=1-weight),
                    all_in_loss=dict(joint_es=.01, stress_loss=dict(gap=.02)),
                    budget_usage=dict(es=dict(used=.01, reserved_limit=.02)))
    arms = {name: arm(.01, .01, .1) for name in ACTIONS}
    arms["buy"] = arm(.4, .4, .2)
    arms["market"] = arm(.5, .5, .2)
    arms["buy"]["hard_vetoes"] = ["liquidity"]
    arms["market"]["hard_vetoes"] = ["budget"]
    arms["sell"] = arm(-.001, -.001, 0.)
    arms["reduce"] = arm(.005, .005, .05)
    return dict(scenario_weights=dict(up=.5, down=.5), alternatives=arms)


def test_vetoes_dominate_mean_and_equal_exposure_is_one_preference():
    j = judge(book(), 1/6)
    assert j["state"] == "CONDITIONAL"
    assert j["preference"] == ["hold", "wait"]
    assert set(j["lower_log_gaps"]) == {"reduce", "sell"}


def test_uncertainty_revokes_nominal_lead():
    r = book()
    a = r["alternatives"]["reduce"]
    a["scenario_returns"] = dict(up=.1, down=-.06)
    a["expected_log_utility"] = (math.log1p(.1) + math.log1p(-.06))/2
    assert judge(r, 0)["preference"] == ["reduce"]
    assert judge(r, 1/6)["state"] == "ABSTAIN"


def test_no_action_survives_all_vetoes():
    r = book()
    for a in r["alternatives"].values():
        a["hard_vetoes"] = ["veto"]
    assert judge(r, 1/6)["state"] == "ALL_BLOCKED"


@pytest.mark.parametrize("field,value", [
    ("funding", {"residual_cash": -.01}), ("expected_log_utility", .35),
    ("all_in_loss", None), ("budget_usage", {}), ("scenario_returns", {"up": .02}),
])
def test_missing_or_mismatched_numbers_fail_closed(field, value):
    r = book()
    r["alternatives"]["sell"][field] = value
    assert judge(r, 1/6)["state"] == "INSUFFICIENT"


def test_bad_weights_fail_closed():
    r = book()
    r["scenario_weights"]["up"] = .4
    assert judge(r, 0)["state"] == "INSUFFICIENT"


def test_split_units_exclude_same_date_and_isolate_after_cutoff():
    early, cut, later = map(pd.Timestamp, ["2021-01-01", "2021-05-01", "2022-01-01"])
    actions = {cut: 4, later: 10}
    assert scale(actions, early, cut) == 4
    assert scale(actions, cut) == 10
    assert scale(actions, cut, cut) == 1


def test_wrong_accession_cannot_reuse_comparatives():
    f = pd.DataFrame([dict(cik="0001045810", accession="wrong", fiscal_end=pd.Timestamp("2021-01-31"))])
    assert supplement("NVDA", f) == []


def test_missing_and_modified_checkpoint_rejected(tmp_path):
    a = Inputs(tmp_path / "data")
    with pytest.raises(Blocked, match="Incomplete"):
        a.checkpoint("market")
    a.ledger["market"] = {"status": "DONE", "receipt": "wrong"}
    m = a.derived / "market"
    m.mkdir(parents=True)
    (m / "result.json").write_text("{}")
    with pytest.raises(Blocked, match="Changed"):
        a.checkpoint("market")


@pytest.mark.skipif(not os.environ.get("RESEARCH_ACCEPTANCE_BIN"), reason="private archive required")
def test_private_cross_language_contract(tmp_path):
    exe = str(Path(os.environ["RESEARCH_ACCEPTANCE_BIN"]).resolve())

    def call(*args, code=0):
        result = subprocess.run([exe, *args, "--json"], cwd=tmp_path,
                                capture_output=True, text=True, timeout=60)
        assert result.returncode == code, result.stdout[:200]
        assert not result.stderr
        v = json.loads(result.stdout)
        assert v["execution_allowed"] is False and v["action"] == "NO_ACTION"
        return v

    assert call("doctor")["environment"]["health"] == "READY"
    status = call("status")["status"]
    assert status["annual_clocks"]["originals_checked"] == 58
    assert status["independent_certifications"] == 0
    a, m, n = call("compare", "AAPL", "MSFT", "NVDA")["companies"]
    assert [r["price"] for r in (a, m, n)] == pytest.approx([165.30, 330.59, 326.76])
    assert n["units"]["price_multiplier"] == 10 and n["share_multiplier"] == 4
    assert len(n["units"]["corrections"]) == 4
    assert n["estimate"]["share_count"] == 2.48e9
    for r in (a, m, n):
        assert r["estimate"]["status"] == "both"
        assert r["market"]["daily_excess"]["n"] == 126
        assert len(r["record"]["alternatives"]) == 6
        assert r["record"]["alternatives"]["buy"]["hard_vetoes"]
    for task in ("decision", "analyze", "valuation"):
        r = call(task, "msft")["companies"][0]
        assert r == m
    sealed = call("replay", "STX", "--as-of", "2017-09-29")["companies"][0]
    assert sealed["seal_match"] and "realized" not in sealed
    case = call("backtest", "STX", "--as-of", "2017-09-29")["evaluation"]
    assert case["record"] == sealed["record"] and case["judgment"] == sealed["judgment"]
    assert case["realized"]["sell"]["versus_wait"] < 0
    conflict = call("backtest", "M", "--as-of", "2017-06-30", code=3)["evaluation"]
    assert conflict["withheld"] == "material_return_conflict" and "realized" not in conflict
    b = call("backtest", "--verify-r")["backtest"]
    assert b["r_check"] == "VERIFIED" and b["max_net_error"] < 1e-11
    assert b["actions"] == status["actions"] == 1098
    assert b["budget_misses"] == 23 and b["conditional"]["hard_vetoes"] == 0
    assert b["conditional"]["versus_wait"]["mean"] < 0
    event = call("events", "--verify-r")["events"]
    assert event["r_check"] == "VERIFIED" and event["pairs"] == b["budget_misses"]
    assert event["original_nearby_results"] == b["event_details"]["results_item"]
    assert sum(event["actual"]["cases"].values()) == event["pairs"]
    assert sum(event["placebo"]["controls"].values()) == event["control_slots"]
    assert call("analyze", "AAPL", "--as-of", "2026-01-02", code=3)["error"]
    assert call("status", "--data", str(tmp_path), code=3)["error"]
    partial = call("compare", "MSFT", "UNKNOWN", code=3)["companies"]
    assert partial[0] == m and partial[1]["judgment"]["state"] == "INSUFFICIENT"
    assert not list(tmp_path.iterdir())


def test_clock_next_session_and_unknown_precedence():
    from timing import classify, cutoff
    sessions = pd.to_datetime(["2017-06-15", "2017-06-16", "2017-06-19", "2017-06-20"])
    thu, fri, mon, _ = sessions
    assert classify(sessions, mon, [thu], False) == "earlier"
    assert classify(sessions, mon, [fri], False) == "same"
    assert classify(sessions, mon, [mon], False) == "later"
    assert classify(sessions, mon, [thu], True) == "unknown"
    assert classify(sessions, mon, [], False) == "none"
    assert cutoff(sessions, fri, None) is None
    assert cutoff(sessions, fri, "2017-06-19T02:00:00Z") is None
    assert cutoff(sessions, fri, "2017-06-16T22:12:00Z") == fri


def test_matched_bounds_weight_sets_equally_and_allow_unknowns():
    from timing import bounds
    slots = pd.DataFrame(dict(pair=[0, 0, 1, 1, 1], breach=[True, False, True, False, False],
                              kind=["same", "unknown", "unknown", "earlier", "later"]))
    assert bounds(slots) == pytest.approx([-.25, .75])
    with pytest.raises(Blocked, match="Broken matched"):
        bounds(slots.iloc[1:])
