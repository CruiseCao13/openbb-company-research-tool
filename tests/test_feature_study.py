"""Synthetic controls for timestamp safety and the distribution fit."""
from datetime import date, timedelta

import numpy as np
import pytest

from research.core.feature_study import (
    design, direction_anchor, fit_predict, market_inputs, split_year, weight_dates,
)


def test_price_cutoff_and_missing_marks():
    # A known gross gain, followed by an arbitrary unobserved future shock.
    path = [None] + [1.01, .99]*32 + [100.]
    x = market_inputs(path, path, 63)
    assert x["market_return"] == pytest.approx(1.01**32 * .99**31 - 1)
    assert x["vol21"] == pytest.approx(np.log(np.std(np.log(path[43:64]), ddof=1)))
    assert x == market_inputs(path[:64], path[:64], 63)
    path[1] = None
    with pytest.raises(ValueError, match="window"):
        market_inputs(path, path, 63)


def test_settlement_purge_and_weighting():
    rows = [dict(origin="2019-11-20", end="2019-12-23"),
            dict(origin="2019-12-03", end="2020-01-03"),
            dict(origin="2020-01-02", end="2020-02-04")]
    assert split_year(rows, 2020) == ([0], [2])
    assert weight_dates(["a", "a", "b"]) == pytest.approx(np.array([.5, .5, 1])/21)


def test_fixed_direction_changes_only_severity():
    anchored = direction_anchor([.1, .2, .4, .3], [.3, .1, .1, .5])
    assert anchored == pytest.approx([.225, .075, .7/6, 3.5/6])
    assert sum(anchored[:2]) == pytest.approx(.3)
    assert sum(anchored) == pytest.approx(1)


def test_training_only_standardization_and_symmetric_fit():
    x = np.array([[1.], [3.], [2.], [1e6]])
    tr, te = design(x[:2], x[2:], np.ones(2))
    np.testing.assert_allclose(tr[:, -1], [-1., 1.])
    np.testing.assert_allclose(te[:, -1], [0., 5.])
    probs = fit_predict(np.ones((4, 1)), np.arange(4), np.ones(4), np.ones((2, 1)))
    np.testing.assert_allclose(probs, np.full((2, 4), .25))
    p = fit_predict(np.ones((4, 1)), np.zeros(4, dtype=int), np.ones(4), np.ones((2, 1)))
    np.testing.assert_allclose(p[0], [4.5/6, .5/6, .5/6, .5/6], atol=1e-6)


def _toy(i, ticker="A"):
    origin = date(2014, 4, 1) + timedelta(days=31*i)
    return dict(origin=origin.isoformat(), start=(origin+timedelta(days=1)).isoformat(),
                end=(origin+timedelta(days=30)).isoformat(), ticker=ticker,
                filed=(origin-timedelta(days=5)).isoformat(), probabilities=[.25]*4,
                references=dict(past_frequency=[.2, .2, .4, .2], history18=[.25]*4, peers18=[.25]*4),
                realized_return=[-.11, -.05, .07, .11][i%4], market_return=.01*(i%8),
                market_vol=-3.+i%3/10, vol21=-4+.1*(i%5), vol63=-4.1+i%3/10,
                fundamental=.1*(i%4), valuation=.02*(i%5))


def test_walk_forward_counterfactual_and_matched_samples():
    from research.core.feature_study import forecast, summarize

    rows = [_toy(i) for i in range(84)]
    expected, folds = forecast(rows, ["A"], financials=True, years=[2020])
    assert folds[0]["last_train_end"] < "2020-01-01"
    assert folds[0]["train_periods"] >= 63 and expected
    # Even a 2019 signal with a 2020 target is unavailable to the fit.
    changed = [dict(r, realized_return=.25) if r["end"] >= "2020-01-01" else r for r in rows]
    new, _ = forecast(changed, ["A"], financials=True, years=[2020])
    assert any(r["origin"] < "2020-01-01" <= r["end"] for r in rows)
    # Only the sequential benchmark can update within the test year, and
    # only once a changed outcome actually matures.
    for a, b in zip(new, expected, strict=True):
        for model in a["forecasts"]:
            if model != "cohort":
                assert a["forecasts"][model] == b["forecasts"][model]
    last = rows[-1]
    single = [dict(r, realized_return=-.8) if r == last else r for r in rows]
    one, _ = forecast(single, ["A"], financials=True, years=[2020])
    assert [r["forecasts"] for r in one] == [r["forecasts"] for r in expected]
    assert new[-1]["forecasts"]["cohort"] != expected[-1]["forecasts"]["cohort"]
    result = summarize(expected, folds)
    models = result["models"]
    assert len({m["rows"] for m in models.values()}) == 1
    assert models["severity"]["scores"]["brier"] == pytest.approx(models["climate"]["scores"]["brier"])
    assert "omit_volatility" in models["full"]["comparisons"]
    assert result["by_year"]["2020"]["scores"]["full"] == pytest.approx(models["full"]["scores"])
    assert forecast(rows[:3], ["A"], financials=True, years=[2020])[1][0]["status"] == "SKIPPED"
    with pytest.raises(ValueError, match="duplicate"):
        forecast(rows+[rows[0]], ["A"], financials=False)
    rows[0]["filed"] = rows[0]["origin"]
    with pytest.raises(ValueError, match="filing"):
        forecast(rows, ["A"], financials=True)


@pytest.mark.parametrize("label", [True, float("nan"), float("inf"), float("-inf"), -1.001])
def test_invalid_training_labels(label):
    from research.core.feature_study import forecast
    row = dict(_toy(0), realized_return=label)
    with pytest.raises(ValueError, match="invalid_return"):
        forecast([row], ["A"], financials=False)


def test_rotation_cannot_turn_one_date_into_many_trials():
    from research.core.feature_study import rotation_check

    def item(day, r):
        row = _toy(0)
        origin = date(2020, 1, 1) + timedelta(days=day)
        row.update(origin=origin.isoformat(), start=(origin+timedelta(days=1)).isoformat(),
                   end=(origin+timedelta(days=22)).isoformat(), realized_return=r,
                   forecasts=dict(climate=[.25]*4, example=[.125,.125,.25,.5]))
        return row
    rows = [item(i, .11 if i % 21 else -.05) for i in range(210)]
    x = rotation_check(rows, "climate")["example"]["brier"]
    assert x["starts"] == 21 and x["favorable"] == 20 and x["min"] < 0 < x["max"]
    assert x["median"] == pytest.approx(.25-.25**2)
