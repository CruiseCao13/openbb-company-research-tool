"""Offline EXP-003 validation. Synthetic fixtures only."""

import duckdb
import numpy as np
import pandas as pd
import pytest
from research.experiments.exp003.vintages import asof, history
from research.experiments.exp003.replay import budget, index_bars, ledger
from research.experiments.exp003.valuation import bridge


def test_acceptance_boundary(tmp_path):
    p = tmp_path / "facts.parquet"
    df = pd.DataFrame(
        dict(
            ticker="X",
            cik="1",
            tag="Assets",
            unit="USD",
            begin_date="2020-12-31",
            period="2020-12-31",
            amount=[10, 12],
            accession=["a", "b"],
            form=["10-K", "10-K/A"],
            accepted=pd.to_datetime(["2021-02-01T21:01Z", "2021-03-01T22:00Z"]),
        )
    )
    df.to_parquet(p)
    with duckdb.connect() as db:
        info = history(db, p)
        assert info["changes"] == info["amended_rows"] == 1
        assert asof(db, "2021-02-01T21:00Z").empty
        assert asof(db, "2021-03-01T21:59Z").amount.item() == 10
        assert asof(db, "2021-03-01T22:00Z").amount.item() == 12
        with pytest.raises(ValueError):
            asof(db, "2021-03-02")


def test_bridge():
    assert bridge(100, 10, 30, 4) == (80, 20)
    with pytest.raises(ValueError):
        bridge(10, 0, 0, 0)


def test_budget():
    w = budget([1, 1, 1], [0.05] * 3)
    np.testing.assert_allclose(w, [0.1] * 3)
    np.testing.assert_allclose(budget([1, 1, -1], [0.07, 0.02, 0.01]), [0, 0.25, 0])
    with pytest.raises(ValueError):
        budget([1, 1, 1], [0, np.nan, 0])


def test_ex_date_open():
    frame = pd.DataFrame(
        dict(open=[100, 98], close=[100, 99], dividend=[0, 2], split_ratio=[0, 0])
    )
    b = index_bars(frame)
    assert b.Open.item() == pytest.approx(100)
    assert b.Close.item() == pytest.approx(101)


def test_next_open_fee_and_exit(tmp_path):
    dates = pd.bdate_range("2020-01-01", periods=135)
    b = pd.DataFrame(dict(Open=100.0, High=100.0, Low=100.0, Close=100.0), index=dates)
    b.iloc[-3] = [110, 120, 110, 120]
    b.iloc[-2] = [130, 130, 90, 90]
    plans = pd.DataFrame({"X": [0.25, 0]}, index=[dates[-4], dates[-3]])
    curve, stats = ledger({"X": b}, plans, False, tmp_path)
    count = int(25000 * 0.99 / (110 * 1.001))
    assert stats["fills"] == 2
    assert stats["fees"] == pytest.approx(count * 0.001 * 240)
    assert curve.iloc[-1] == pytest.approx(50000 + count * (20 - 0.24))
    assert curve.iloc[0] == 50000


def test_six_session_es():
    from research.finance import tail_loss

    assert tail_loss([-0.1, 0.0, 0.0, 0.0, 0.0, 0.0])[1] == pytest.approx(0.1)
