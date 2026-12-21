"""Synthetic regression checks, plus arithmetic on the frozen public aggregates."""

from hashlib import sha256
import json
import duckdb
import numpy as np
import pandas as pd
import pytest
from research.__main__ import main
from research.panel.features import quarantine, attach_value, market
from research.panel.statistics import ranked, slopes, hac, forecast, adjust, folds
from research.panel.replay import HERE
from research.panel.decisions import compare
from research.panel.universe import membership


def test_expiring_spells(tmp_path):
    path = tmp_path / "spans"
    path.write_text(
        "ticker,company,start_date,end_date\nABC,old,2006-01-01,2012-01-02\nABC,new,2018-05-01,\nAAPL,omit,2010-01-01,\n"
    )
    a = membership(path)
    assert len(a) == 2 and a.security_id.nunique() == 2
    assert a.end_date.iloc[0] == pd.Timestamp("2012-01-01") and pd.isna(
        a.end_date.iloc[1]
    )


def test_predecessor_blocks_only_from_boundary():
    dates = pd.to_datetime(["2015-01-25", "2015-01-26"])
    u = pd.DataFrame(
        dict(
            ticker="MDT",
            cik="0000064670",
            day=dates,
            mark=dates,
            cusip="example",
            stage="eligible",
        )
    )
    assert quarantine(u).stage.tolist() == ["eligible", "issuer_transition"]


def test_share_units_cannot_be_guessed():
    with duckdb.connect() as db:
        db.execute(
            "create table corporate_actions(ticker varchar, day date, ratio varchar, kind varchar)"
        )
        db.execute(
            "insert into corporate_actions values ('A','2019-02-08','2:1','factor')"
        )
        date = pd.Timestamp("2019-01-30")
        x = pd.DataFrame(
            dict(
                ticker="A",
                period=date,
                mark=date,
                day=date,
                archive_close=5.0,
                shares=[10.0, 1.0],
                manager_shares=3.0,
                shares_date=date,
                equity=80.0,
                assets=100.0,
            )
        )
        v = attach_value(db, x)
        assert v.book_to_market.iloc[0] == pytest.approx(0.8)
        assert pd.isna(v.book_to_market.iloc[1]) and v.unit_conflict.iloc[1]


def test_missing_quotes_and_dividend():
    dates = pd.bdate_range("2017-01-02", "2017-04-28")
    frame = pd.DataFrame(
        dict(
            day=dates,
            ticker="A",
            security_id="a",
            volume=100.0,
            dividend=0.0,
            px_close=100.0,
            archive_close=100.0,
        )
    )
    frame.loc[frame.day == "2017-02-14", "dividend"] = 5.0
    frame.loc[frame.day == "2017-03-10", "px_close"] = np.nan
    with duckdb.connect() as db:
        db.register("daily", frame)
        db.execute("create table links as select distinct security_id from daily")
        db.execute("create table calendar as select day from daily")
        db.execute(
            "create table comparisons(ticker varchar,date date,price_bp double,reinvest_bp double, adjusted_bp double,volume_rel double)"
        )
        x = market(db)
        assert x.r1.iloc[0] == pytest.approx(0.05)
        assert pd.isna(x.r1.iloc[1]) and pd.isna(x.loss.iloc[1])
        assert x.r1.iloc[2] == pytest.approx(0) and pd.isna(x.r1.iloc[-1])


def sample():
    rng = np.random.default_rng(3)
    dates = pd.date_range("2014-01-31", "2016-12-31", freq="ME")
    x = pd.DataFrame(dict(day=dates.repeat(45), cik=np.tile(np.arange(45), len(dates))))
    x["security_id"] = x.cik.astype(str)
    x["sic2"] = x.cik % 4
    x["seen_days"] = 0
    for name in [
        "lag_ret",
        "vol",
        "size",
        "impact",
        "excess1",
        "activity",
        "manager_delta",
        "cash_score",
        "book_to_market",
    ]:
        x[name] = rng.normal(size=len(x))
    return x


def test_industry_and_calendar_hac():
    x = sample()
    x["loss"] = 0.17 * x.impact + 5 * x.lag_ret + 0.02 * x.sic2
    a, m = slopes(x, "impact", "loss", 1)
    assert a["months"] == 36 and np.allclose(m.slope, 0.17)
    dates = pd.date_range("2010-01-31", periods=16, freq="ME").delete([2, 5])
    y = pd.Series(np.cos(np.arange(len(dates))) + 0.35)
    obs = hac(dates, y, 6)
    # Calendar-spaced Bartlett sum, independent from the statsmodels call.
    e = (y - y.mean()).to_numpy()
    dist = np.abs(
        np.subtract.outer(dates.to_period("M").asi8, dates.to_period("M").asi8)
    )
    sd = np.sqrt(e @ np.maximum(0, 1 - dist / 7) @ e) / len(e)
    assert obs["ci95"] == pytest.approx(
        y.mean() + np.array([-1, 1]) * 1.95996398454 * sd
    )


def test_no_training_on_incomplete_labels_or_future_composition():
    x = sample()
    train = list(folds(x, "excess1", 12))
    assert train[0][0] == 2016 and train[0][1].day.max().year == 2014
    y = ranked(x, ["impact"])
    _, a = forecast(y, "impact", "excess1", 1)
    x.loc[x.day.dt.year == 2016, "excess1"] = np.nan
    _, b = forecast(ranked(x, ["impact"]), "impact", "excess1", 1)
    assert np.allclose(a.plus, b.plus)
    assert b.actual.isna().sum() == 12 * 45


def test_no_promotion_of_missing_winner(tmp_path):
    x = sample()
    x["r1"] = np.nan
    x["market1"] = 0.01
    x["cash1"] = 0.001
    x["accession"] = x["holder_ref"] = "synthetic"
    ff = pd.DataFrame(
        {"RF": 0.001, "Mkt-RF": 0.009},
        index=pd.period_range("2010-01", "2016-12", freq="M"),
    )
    s = compare(x, ff, tmp_path)
    assert s["complete_sets"] == 0 and s["first_pick"]["resolved"] == 0
    d = pd.read_csv(tmp_path / "decision_log.csv")
    assert d.opportunity_gap.isna().all() and set(d.gate) == {"NO_ACTION"}
    assert set(d.option) == {"first_pick", "other_stock", "market", "cash", "half_risk"}


def test_public_claims_and_six_family_slots():
    summary = json.loads((HERE / "evidence/summary.json").read_text())
    assert summary["action"] == "NO_ACTION" and not summary["execution_allowed"]
    assert (
        summary["protocol_sha256"]
        == sha256((HERE / "PROTOCOL.md").read_bytes()).hexdigest()
    )
    results = summary["tests"]
    assert len(results) == 6
    expected = {k: v["holm"] for k, v in results.items()}
    assert {k: v["holm"] for k, v in adjust(results).items()} == pytest.approx(expected)
    assert not summary["upstream_verified"] and not summary["verified_execution_costs"]
    results["H2"].pop("p")
    assert adjust(results)["H2"]["finding"] == "unidentified"


def test_cli_fails_closed(tmp_path):
    args = [
        "panel",
        "--database",
        str(HERE / "pins.json"),
        "--output",
        str(tmp_path / "new"),
    ]
    with pytest.raises(SystemExit):
        main(args)
    bad = tmp_path / "corrupt.duckdb"
    bad.write_bytes(b"invalid")
    args[2] = str(bad)
    with pytest.raises(ValueError, match="capture mismatch"):
        main(args)
    assert not (tmp_path / "new").exists()
