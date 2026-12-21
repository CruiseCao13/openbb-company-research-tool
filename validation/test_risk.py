"""Synthetic portfolio checks."""

import numpy as np
import pandas as pd
import pytest
from research.panel.risk import paired, step, targets


def test_post_fee_and_drift():
    old = np.zeros(2)
    w = np.array([0.5, 0.25])
    after, metrics = step(old, w, np.array([0.10, 0.0]), 0.0)
    assert metrics["net"] == pytest.approx(1.05 / (1 + 0.001 * 0.75) - 1)
    np.testing.assert_allclose(after, [0.55 / 1.05, 0.25 / 1.05])
    _, next_period = step(after, w, np.zeros(2), 0.0)
    assert next_period["turnover"] > 0


def test_match_and_trailing():
    d = pd.DataFrame(np.random.default_rng(7).normal(size=(24, 5)))
    w, v = targets(d)
    assert v["vol_inverse"] == pytest.approx(v["vol_equal"])
    assert w["gross_inverse"].sum() == pytest.approx(w["gross_equal"].sum())
    d.iloc[:12, :] += 10000
    w2, _ = targets(d)
    for k in w:
        assert w[k].sum() <= 0.75 + 1e-10
        np.testing.assert_allclose(w[k], w2[k])


def test_null():
    d = np.arange(84) / 1000
    q = paired(d, d)
    assert q["ce_gap"] == 0
    assert q["bootstrap95"] == [0.0, 0.0]
    assert q["bootstrap_p_two_sided"] == 1.0


def test_bad_data():
    with pytest.raises(ValueError):
        targets(pd.DataFrame(np.zeros((12, 3))))
    with pytest.raises(ValueError):
        step(np.zeros(1), np.ones(1), np.zeros(1), 0.0)
