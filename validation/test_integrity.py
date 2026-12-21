"""Synthetic boundary tests plus consistency of published post-hoc aggregates."""

import json
import numpy as np
import pandas as pd
import pytest
from research.__main__ import main
from research.panel.integrity.choices import bounded, match
from research.panel.integrity.valuation_inputs import extract
from research.panel.integrity.valuation import extract_year, scenario
from research.panel.integrity.verify import check_valuation
from research.panel.integrity.stability import effect
from research.panel.integrity.run import HERE


def test_quarantine_year_and_wrong_issuer():
    with pytest.raises(ValueError):
        extract({"cik": 100}, "0000000101")
    row = {"form": "10-K", "filed": "2022-01-01"}
    doc = {
        "cik": 100,
        "facts": {
            "us-gaap": {"CommonStockSharesOutstanding": {"units": {"shares": [row]}}}
        },
    }
    assert extract(doc, "0000000100") == []


def test_no_mixed_period_or_duplicate_flows():
    begin, end = pd.Timestamp("2015-01-01"), pd.Timestamp("2015-12-31")
    f = pd.DataFrame(
        dict(
            field=["cash_generated", "cash_spent"],
            start=begin,
            end=end,
            value=[11.0, 10.0],
        )
    )
    assert extract_year(f, end) == (end, 11.0, 10.0)
    assert extract_year(pd.concat([f, f.iloc[[1]].assign(value=7.0)]), end) is None
    f.loc[1, "start"] = pd.Timestamp("2015-02-01")
    assert extract_year(f, end) is None


def test_forward_reverse_consistency_and_corrupt_value():
    s = scenario(15, 60, 5, 0.10)
    f = pd.DataFrame([dict(**s, reported_cash=15, shares=60, price=5)])
    assert check_valuation(f) == {"dcf": 1, "reverse": 1}
    with pytest.raises(ValueError):
        check_valuation(f.assign(estimated_per_share=10.0))
    with pytest.raises(ValueError):
        scenario(15, 0, 5, 0.1)


def test_invalid_risk_does_not_lever():
    w = bounded([0, -1, np.nan, 0.01, 0.05])
    assert w == pytest.approx([0, 0, 0, 0.25, 0.1])
    shares = match(w, np.array([1, 1, 1, 1, 0.02]), np.array([1, 1, 1, 0.05, 0.01]))
    assert np.isnan(shares[3]) and shares[4] == pytest.approx(0.2)
    with pytest.raises(ValueError):
        match(w, np.ones(5), np.zeros(5))


def test_missing_paired_month_is_not_zero():
    x = pd.DataFrame(
        dict(
            day=pd.date_range("2015-01-31", periods=3, freq="ME"),
            security_id="test",
            base=[1.0, 0.0, 1.0],
            plus=[0.5, 0.0, 0.5],
            actual=[0.0, np.nan, 0.0],
        )
    )
    d, m = effect(x)
    assert d["rows"] == 2 and len(m) == 2 and "p" not in d
    assert d["relative_mse_gain"] == pytest.approx(0.75)


def test_release_input_safety(tmp_path):
    with pytest.raises(ValueError):
        main(
            [
                "integrity",
                "--snapshot",
                str(tmp_path),
                "--output",
                str(tmp_path / "new"),
            ]
        )
    with pytest.raises(SystemExit):
        main(
            ["integrity", "--snapshot", str(tmp_path), "--output", str(HERE / "inside")]
        )


def test_public_controls():
    report = json.loads((HERE / "evidence/summary.json").read_text())
    assert report["action"] == "NO_ACTION" and not report["execution_allowed"]
    assert (
        not report["confirmed_independent_pair"] and not report["real_portfolio_fills"]
    )
    assert (
        report["settlements"]["missing_returns"]
        == report["settlements"]["old_securities"]
    )
    assert report["disclosure_clock"]["panel_alignment"]["eligible_outside_window"] == 0
    assert report["independent_checks"]["dcf"] == report["cash_flow"]["originals"] * 3
    assert (
        sum(
            report["observed_trading_costs"][k]["issuer_months"]
            for k in ["market", "marketable_limit"]
        )
        == report["independent_checks"]["venue_cells"]
    )
    a = report["actions"]["assumed_costs_bp"]["10"]["options"]
    assert a["same_gross"]["mean_exposure"] == a["bounded"]["mean_exposure"]
