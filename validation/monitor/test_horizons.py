"""Small synthetic counterexamples to lookahead, broken price bases and selection."""
import duckdb
import numpy as np
import pandas as pd
import pytest

from examples.horizon_panel import roster, suspicious_split, tape, windows
from examples.horizon_study import study
from research.core.horizons import _comparison, forecast, tasks


def test_signal_clock_gaps_and_cash():
    logs = np.zeros((400, 2))
    logs[126] = np.log(1.05)
    logs[127] = np.log(2)  # the signal to entry jump cannot enter either return
    logs[128] = np.log((108+2)/100)
    idx = np.array([126])
    names = pd.Index(["A", "B"])
    base = windows(logs, idx, names, np.array([400, 133]))
    assert np.exp(base.r5.iloc[0]) == pytest.approx(1.05)
    assert base.y5.tolist() == [.1, .1]
    assert np.isnan(base.y21.iloc[1]) and base.y252.iloc[0] == .1
    logs[129, 0] = np.nan
    logs[40, 1] = np.nan
    result = windows(logs, idx, names, np.array([400, 400]))
    assert result.ticker.tolist() == ["A"]
    assert np.isnan(result.y5.iloc[0])
    assert result.r5.iloc[0] == base.r5.iloc[0]


def test_split_rule():
    assert suspicious_split(6.12/.29, 1/25)
    assert suspicious_split(1/3, 3)
    assert not suspicious_split(1.01, 3)
    assert not suspicious_split(2, 3)


def test_quote_gaps_and_split_sensitivity(tmp_path):
    days = pd.Index(pd.bdate_range("2019-12-02", periods=65).strftime("%Y-%m-%d"))
    prices = pd.DataFrame(dict(symbol="A", report_date=days, close=100., volume=10))
    prices.loc[30:50, "volume"] = 0
    events = pd.DataFrame(dict(symbol=["A"], report_date=[days[3]], amount=[2.]))
    splits = pd.DataFrame(dict(symbol=["A"], report_date=[days[9]], split_factor=["2:1"]))
    paths = {}
    with duckdb.connect() as db:
        for key, df in (("stock_prices", prices), ("stock_dividend_events", events),
                        ("stock_split_events", splits)):
            paths[key] = str(tmp_path / f"{key}.parquet")
            db.from_df(df).write_parquet(paths[key])
        for strict in (False, True):
            logs, audit, stop = tape(db, paths, pd.Index(["A"]), days, [], exclude_splits=strict)
            assert stop[0] == 50
            assert np.isnan(logs[9:11]).all() == strict
            assert np.isnan(logs[30:52]).all()
            assert np.exp(logs[3, 0]) == pytest.approx(1.02)
            assert audit["stock_prices_quarantined"] == 21


def test_roster_collisions_and_future_link(tmp_path):
    shares = pd.DataFrame(dict(
        ticker=["A", "B", "C", "D"], issuer_cik=["000000000"+x for x in "1223"],
        cusip=["12345678"+x for x in "1234"], period_of_report="2019-09-30",
        accepted_at=pd.Timestamp("2019-11-01", tz="UTC"), knowledge_estimated=False,
        match_confidence="high", put_call=None, shares_or_principal_type="SH", title_of_class="COM"))
    index = pd.DataFrame(dict(symbol=["A", "A", "D", "D"], form_type="10-K",
                              filing_date=["2019-03-01", "2022-09-09", "2019-01-01", "2019-10-01"],
                              cik=["000000000"+x for x in "1434"]))
    index["acceptance_date_time"] = index.filing_date
    with duckdb.connect() as db:
        paths = {"holdings": str(tmp_path/"holdings"), "stock_sec_filing": str(tmp_path/"sec")}
        db.from_df(shares).write_parquet(paths["holdings"])
        db.from_df(index).write_parquet(paths["stock_sec_filing"])
        result, audit = roster(db, paths)
    assert audit == dict(candidate_keys=4, unique=2, linked=1, eligible=1)
    assert result[result.status == "eligible"].ticker.tolist() == ["A"]
    assert result.conflict.iloc[0] == "2022-09-09"


def sample():
    days = pd.Index(pd.bdate_range("2019-01-01", periods=410).strftime("%Y-%m-%d"))
    i = np.arange(135, 345, 5)
    spy = pd.DataFrame(dict(i=i, ticker="SPY", y21=0., r5=0., r21=.02, r126=.04, v21=.01, v126=.02))
    stock = pd.concat([spy.assign(ticker=t, test=t=="B") for t in ("A", "B")], ignore_index=True)
    stock["y21"] = np.resize([-.11, -.1, 0., .08, np.nan], len(stock))
    stock["v21"] = np.linspace(.01, .04, len(stock))
    return stock, spy, days


def test_labels_purge_and_future_mutation():
    stocks, spy, days = sample()
    frame = tasks(stocks, spy, 21, days)
    assert frame.nonloss[:4].tolist() == [0, 0, 1, 1]
    assert frame.beat_spy[:4].tolist() == [0, 0, 0, 1]
    assert frame.loss_gt_10pct[:4].tolist() == [1, 0, 0, 0]
    before, folds = forecast(frame, 21, [2020])
    assert folds[0]["trained_through"] < "2020-01-01"
    assert before.ticker.unique().tolist() == ["B"]
    assert before.actual.isna().any()
    stocks.loc[(stocks.test | (stocks.i+22 >= days.searchsorted("2020"))), "y21"] = -.5
    after, _ = forecast(tasks(stocks, spy, 21, days), 21, [2020])
    pd.testing.assert_frame_equal(before.drop(columns="actual"), after.drop(columns="actual"))
    stocks.loc[0, "test"] = True
    with pytest.raises(ValueError, match="mixed issuer"):
        tasks(stocks, spy, 21, days)


def test_equal_dates_and_unobserved_bounds():
    x = pd.DataFrame(dict(i=[5, 5, 26], origin=["2021-01-01"]*2+["2021-02-01"],
                          actual=[1., np.nan, 0.], full=[.8, .9, .5], history=.5))
    score = _comparison(x, "full", "history", 21)
    assert score["brier"] == pytest.approx((.04+.25)/2)
    assert score["nonoverlap"]["n"] == 2
    assert score["missing_bounds"] == pytest.approx([(.21-.56)/4, (.21+.24)/4])


def test_private_destinations_only(tmp_path):
    with pytest.raises(ValueError, match="new private"):
        study(tmp_path, tmp_path/"unexpected")
    assert not (tmp_path/"unexpected").exists()


def test_calibration_has_independent_recent_baseline():
    from hashlib import sha256
    from research.core.horizons import recalibration

    ids = [f"{n:010d}" for n in range(100)]
    keys = {tuple(b & 1 for b in sha256(k.encode()).digest()[:2]): k for k in ids}
    sample = pd.DataFrame(dict(ticker=["A", "A", "A", "B", "B"], i=[0, 21, 42, 0, 63],
                               origin=["2021-02-01", "2021-03-02", "2021-12-31",
                                       "2021-02-01", "2022-04-01"],
                               end=["2021-03-03", "2021-04-05", "2022-02-02",
                                    "2021-03-03", "2022-05-03"],
                               task="nonloss", history=.6, full=[.4, .7, .9, .5, .7],
                               actual=[0., 1., 1., 0., 1.]))
    ids = {"A": keys[1, 0], "B": keys[1, 1]}
    check = recalibration(sample, ids, years=[2022])["nonloss"]
    assert check["forecasts"] == 1
    assert check["comparisons"]["recent"]["baseline"] == .25
    with pytest.raises(ValueError, match="training issuer"):
        recalibration(sample, {**ids, "B": keys[0, 0]}, years=[2022])
