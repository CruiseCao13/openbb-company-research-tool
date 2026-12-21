"""Synthetic regressions. No private observations or external requests."""

import numpy as np
import pandas as pd
import pytest
from research.experiments.exp004.ledger import Book, Window, breaches
from research.experiments.exp004.kelly import bounded, paths
from research.experiments.exp004.evidence import vintage, observable
from research.experiments.exp004.study import replay


@pytest.fixture
def win():
    return Window(np.full((126, 3), -0.01))


def test_unified_capital(win):
    book = Book()
    book.units[0] = 400
    book.cash = 60000
    prices = np.full(3, 100.0)
    target = np.array([0.25, 0.0, 0.0])
    post, w, vol, fee = book.reset(prices, target, win)
    # Sell 40k minus 25% of final NAV. Independent closed form.
    assert post == pytest.approx((100000 - 40) / 0.99975)
    assert fee == pytest.approx(0.001 * (40000 - post * 0.25))
    assert book.units[0] * 100 == pytest.approx(post / 4)
    assert max(w) == pytest.approx(0.25)


def test_gap_repair_and_atomic_rejection(win):
    b = Book()
    target = np.array([0.25, 0.0, 0.0])
    b.reset(np.ones(3), target, win)
    gap = np.array([2.0, 1.0, 1.0])
    assert breaches(win.risk(b.mark(gap)[1])) == ["max_name", "stress"]
    before = b.cash, b.units.copy()
    with pytest.raises(ValueError):
        b.reset(gap, np.array([0.4, 0.0, 0.0]), win)
    assert b.cash == before[0] and np.array_equal(b.units, before[1])
    b.reset(gap, target, win)
    assert not breaches(win.risk(b.mark(gap)[1]))


def test_joint_tail():
    r = np.zeros((126, 3))
    for i in range(3):
        r[7 * i : 7 * i + 7, i] = -0.1
    w = Window(r)
    np.testing.assert_allclose(w.risk(np.full(3, 0.2)), [0.2, 0.6, 0.02, 0.06, 0.12])
    plans = w.plans([True, False, True])
    for p in plans.values():
        assert not breaches(w.risk(p))
    for key, i in [("gross", 1), ("joint", 2)]:
        assert w.risk(plans[key + "_active"])[i] == pytest.approx(
            w.risk(plans[key + "_basket"])[i]
        )


@pytest.mark.parametrize(
    "bad", [np.zeros((125, 3)), np.zeros((126, 3)), np.full((126, 3), np.nan)]
)
def test_bad_risk(bad):
    with pytest.raises(ValueError):
        Window(bad)


def test_positive_edge_required():
    assert bounded(0.55) == bounded(0.48) == 0
    assert 0 < bounded(0.60) < 0.20
    stress = np.array([[1.0, -5.0, -5.0, 1.0], [-5.0, -5.0, -5.0, -5.0]])
    assert paths(stress, 0.2, False)["ruin"] == 1
    assert paths(stress, 0.2, True)["max_drawdown"] <= 0.2 + 1e-12


def test_vintage(tmp_path):
    p = tmp_path / "m"
    p.write_text("observation_date,G_20240930\n2024-04-01,1\n")
    assert vintage(p, "G", "2024-09-30").iloc[0] == 1
    with pytest.raises(ValueError):
        vintage(p, "G", "2024-07-31")
    df = pd.DataFrame(
        dict(
            known_by=["2024-07-31", "2024-09-30"],
            series="G",
            observation="2024-04-01",
            level=[1, 2],
        )
    )
    df["available_after"] = df.known_by
    assert observable(df, "2024-09-30").level.item() == 1
    assert observable(df, "2024-10-01").level.item() == 2


@pytest.mark.parametrize("reserve", [0.0, 0.2])
def test_future_changes_never_select_targets(tmp_path, reserve):
    ix = pd.bdate_range(end="2022-12-30", periods=135).append(
        pd.bdate_range("2023-01-03", periods=12)
    )
    close = 100 * np.cumprod(1 + np.resize([0.012, -0.005], len(ix)))
    frame = pd.DataFrame(
        dict(close=close, open=close, dividend=0.0, split_ratio=0.0), index=ix
    )

    def get():
        replay({k: frame for k in "ABC"}, tmp_path, reserve=reserve)
        return pd.read_json(tmp_path / "decisions.jsonl", lines=True)

    a = get()
    frame.iloc[-1, 0] *= 1.5
    b = get()
    assert a.target.tolist() == b.target.tolist()
    assert a.p_up.tolist() == b.p_up.tolist()
    assert not a.end_nav.equals(b.end_nav)


def test_reserve_targets_do_not_relax_hard_limits(win):
    from research.experiments.exp004.ledger import LIMIT

    for reserve in (0.0, 0.1, 0.2, 0.3):
        plans = win.plans([True, False, True], reserve=reserve)
        for w in plans.values():
            assert np.all(win.risk(w) <= LIMIT * (1 - reserve) + 1e-10)
            assert not breaches(win.risk(w))
    for bad in (-0.1, 1, np.nan, True):
        with pytest.raises(ValueError):
            win.fit(np.full(3, .25), reserve=bad)
