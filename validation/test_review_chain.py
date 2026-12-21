"""Boundary and attribution fixtures. No historical model replay."""

import json
from datetime import date
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from research.decision.context import _stats, linked_quote
from research.decision.historical import _attach_h5, _losses, score
from research.execution import funding, outcome


@pytest.mark.parametrize("date_value", [date(2016, 1, 4), pd.Timestamp("2016-01-04")])
def test_anchored_date_type_and_ambiguity(date_value):
    df = pd.DataFrame(
        [{"date": date_value, "security_id": "x", "linked_adjusted_day": True}]
    )
    day = pd.Timestamp("2016-01-04")
    assert linked_quote(df, "x", day)
    assert not linked_quote(df, "x", day + pd.Timedelta(days=1))
    assert not linked_quote(df, "other", day)
    assert not linked_quote(pd.concat([df, df]), "x", day)


def test_missing_hypotheses_are_auxiliary(tmp_path):
    auxiliary = []
    assert _stats(tmp_path, None, None, None, auxiliary) is None
    assert auxiliary == ["dated_study_inputs_unavailable"]


def test_h5_rejects_leakage_and_never_joins_other_issue():
    row = SimpleNamespace(
        security_id="x", day=pd.Timestamp("2016-01-04"), cik="0001", accession="a"
    )
    x = pd.DataFrame(
        [
            dict(
                **vars(row),
                h5_status="risk_only",
                h5_base=0.3,
                h5_plus=0.4,
                h5_train_through=row.day,
                h5_clock="proxy",
                h5_training_n=400,
            )
        ]
    )
    e = {"auxiliary": []}
    with pytest.raises(ValueError):
        _attach_h5(e, x, row)
    _attach_h5(e, x.assign(accession="b"), row)
    assert "h5" not in e


def test_stock_loss_uses_previous_drifted_nav():
    p = pd.DataFrame(
        {
            "day": pd.date_range("2016-01-04", periods=2),
            "stock": [0.5, -0.04],
            "market": [0.0, 0.0],
            "cash": [0.0, 0.0],
        }
    )
    result = _losses(p, [0.1, 0.0, 0.9], 0.005)
    assert result["stock_budget_miss_days"] == ["2016-01-05"]
    assert result["worst_stock_contribution"] == pytest.approx(0.15 * 0.04 / 1.05)
    assert result["end_nav"] == pytest.approx(1.044)


def test_cannot_score_unsealed_decisions(tmp_path):
    (tmp_path / "lock.json").write_text(json.dumps({"records": {}}))
    with pytest.raises(ValueError, match="record set"):
        score(tmp_path, tmp_path, tmp_path, tmp_path / "unused")


def test_unknown_terminal_outcome_and_early_scoring_rejected():
    record = {
        "as_of": "2015-01-05",
        "horizon_end": "2015-02-04",
        "assets": ["x"],
        "alternatives": {},
    }
    kw = {"holding_end": "2015-02-04", "asset_returns": {"x": 0.02}, "cash_return": 0.0}
    with pytest.raises(ValueError):
        outcome(record, observed_on="2015-02-03", **kw)
    kw["asset_returns"] = {"x": np.nan}
    with pytest.raises(ValueError):
        outcome(record, observed_on="2015-02-05", **kw)


def test_sale_pays_cost_and_cash_is_not_an_existing_holding():
    book = funding({"x": 0.1}, {"x": 0.0}, 10.0)
    assert book["residual_cash"] == pytest.approx(0.9999)
    assert funding({"x": 0.0}, {"x": 0.0}, 10.0)["residual_cash"] == 1.0
