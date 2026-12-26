"""Deterministic examples. No market or investment claims."""
import json
import math

import numpy as np
import pandas as pd
import pytest

from research.core.business import implied_growth
from research.core.finance import dcf, dcf_path, path_metrics, risk, tail_loss, wacc
from research.core.math import periodic_rate, period_returns, sharpe_ratio


def test_zero_variance_is_local_and_strict_json():
    w = pd.DataFrame(dict(moving=[100., 110., 99.], flat=[1., 1., 1.]))
    r = risk(w, w.index)
    assert r["assets"]["moving"]["sharpe"] == pytest.approx(0, abs=1e-12)
    assert r["assets"]["flat"]["total"] == r["assets"]["flat"]["volatility"] == 0
    assert r["assets"]["flat"]["sharpe"] is None
    assert r["diagnostics"]["flat"] == dict(sharpe="zero_sample_volatility",
                                          sortino="zero_target_downside")
    assert r["correlation"]["flat"]["moving"] is None
    assert r["correlation"]["moving"]["moving"] == 1
    json.dumps(r, allow_nan=False)


def test_two_period_effective_rate_and_denominator():
    w = pd.Series([100., 120., 108.])
    assert periodic_rate(.21, 2) == pytest.approx(.1)
    # Differential returns +.10, -.20. Sample deviation is .15 * sqrt(2).
    assert sharpe_ratio(w, .21, 2, expected_index=w.index) == pytest.approx(-1/3)
    v, errors = path_metrics(w, w.index, periods_per_year=2, annual_rf=.21,
                             annual_target=0, confidence=.75)
    assert not errors
    assert v["annualized_return"] == pytest.approx(.08)
    assert v["sortino"] == pytest.approx(1.)
    assert v["volatility"] == pytest.approx(.3)


def test_independent_schedule_and_missing_observation():
    w = pd.Series([100., 99.], index=[0, 2])
    with pytest.raises(ValueError):
        period_returns(w, expected_index=pd.RangeIndex(3))
    with pytest.raises(ValueError):
        period_returns(w.reindex(range(3)), expected_index=pd.RangeIndex(3))


def test_tail_boundary_and_fractional_weight():
    assert tail_loss([-.4, -.2, .1, .1], .75) == pytest.approx((.2, .4))
    assert tail_loss([-.4, -.2, .1, .1], .625) == pytest.approx((.2, 1/3))
    assert tail_loss([.2, .2, .2]) == pytest.approx((-.2, -.2))
    for c in (0, 1, False, math.nan):
        with pytest.raises(ValueError):
            tail_loss([.1, .2], c)


def test_dcf_paths_and_reversal():
    spec = dict(cash_flow="FCFF", discount_basis="WACC", cash_units="real", rate_units="real")
    # 100 -> 110 -> 99. Discount at 10%, then a level perpetuity of 99.
    r = dcf_path(100, [.1, -.1], .1, 0, **spec)
    assert r["value"] == pytest.approx(100 + (99 + 990) / 1.21)
    assert r["discounted_terminal"] == pytest.approx(990 / 1.21)
    assert r["claim"] == "enterprise"
    for years in (1, 3, 5, 12):
        v = dcf(100, .07, .1, .02, years=years)[0]
        assert dcf_path(100, [.07]*years, .1, .02, **spec)["value"] == pytest.approx(v)
        assert implied_growth(100, v, .1, .02, years=years) == pytest.approx(.07, abs=1e-11)
    for override in [dict(rate_units="nominal"), dict(discount_basis="cost_of_equity")]:
        with pytest.raises(ValueError):
            dcf_path(100, [.1], .1, 0, **(spec | override))
    for bad in (0, -1, 1.1, True):
        with pytest.raises(ValueError):
            dcf(100., .1, .1, 0, years=bad)


def test_currency_rescaling_leaves_metrics_invariant():
    rng = np.random.default_rng(831)
    path = pd.Series(np.exp(rng.normal(.001, .05, 128).cumsum()))
    def values(w):
        return path_metrics(w, w.index, periods_per_year=52, annual_rf=.03,
                            annual_target=.01, confidence=.975)[0]
    for scale in (1e-6, 1e5):
        assert values(path * scale) == pytest.approx(values(path), abs=2e-12)


@pytest.mark.parametrize("bad", [True, np.bool_(True), [0.10, True], [0.1, np.bool_(False)],
                                 "0.1", 0.1j, np.nan, np.inf, [], [[0.1], [0.2]],
                                 np.ma.array([0.1, 0.2], mask=[False, True])])
def test_valuation_rejects_coercion_and_ambiguous_shapes(bad):
    with pytest.raises(ValueError):
        wacc(bad, .05, .4, .25)
    with pytest.raises(ValueError):
        dcf(100., bad, .1, .02)
    with pytest.raises(ValueError):
        dcf_path(100., bad, .1, .02, cash_flow="FCFE", discount_basis="cost_of_equity",
                 cash_units="nominal", rate_units="nominal")


def test_scenario_pairs_respect_labels_and_scalar_broadcasting():
    assert wacc([.1, .2], .05, .4, [.25, .25]) == pytest.approx([.075, .135], abs=1e-15)
    series = pd.Series([.1, .2], index=["base", "high"])
    with pytest.raises(ValueError, match="labels"):
        wacc(series, series[::-1], .4, .25)
    with pytest.raises(ValueError, match="labels"):
        dcf(100, series, series[::-1], 0.)
    indexed = series.set_axis(pd.MultiIndex.from_tuples([("A", 1), ("B", 1)]))
    assert wacc(indexed, .05, .4, .25).index.equals(indexed.index)
    with pytest.raises(ValueError, match="labels"):
        dcf(100, indexed.set_axis(pd.MultiIndex.from_tuples([("A", 1), ("B", None)])), .1, 0.)
    with pytest.raises(ValueError, match="length"):
        dcf([100, 120], [.05], .1, 0.)
    with pytest.raises(FloatingPointError):
        dcf(1e308, .1, .1, 0.)
    # A rate exactly equal to terminal growth is inadmissible even in one scenario.
    with pytest.raises(ValueError):
        dcf(100, .1, [.02, .1], .02)
