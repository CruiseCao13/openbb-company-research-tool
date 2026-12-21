"""Hand-computable fixtures for the annual cash model, separate from private data."""

from types import SimpleNamespace

import duckdb
import numpy as np
import pandas as pd
import pytest

from research.data.drivers import FIELDS, resolve
from research.valuation.diagnostics import _paired, _sensitivity
from research.valuation.model import KEY, NUMERIC, _driver_errors, _error, _forecast, _history
from research.valuation.pricing import capital, market, prices


def reports():
    rows = pd.DataFrame({
        "fiscal_start": pd.to_datetime(["2014-01-01", "2015-01-01", "2016-01-01", "2017-01-01"]),
        "fiscal_end": pd.to_datetime(["2014-12-31", "2015-12-31", "2016-12-31", "2017-12-31"]),
        "available_from": pd.to_datetime(["2015-03-03", "2016-03-03", "2017-03-03", "2018-03-05"]),
        "accession": ["a", "b", "c", "d"],
        "revenue": [100., 110., 900., 120.],
        "operating_income": [15., 16.5, 72., 12.],
        "cfo": [20., 22., 60., 5.],
        "capex": [10., 11., 30., 8.],
        "shares": 20.,
        "censor_from": pd.NaT,
    })
    return rows.assign(filed=rows.available_from - pd.Timedelta(days=1))


def origin():
    fields = reports().iloc[1].to_dict()
    return dict(**fields, day=pd.Timestamp("2016-03-03"), cik="0000000010", ticker="fixture",
                security_id="fixture-1", archive_close=5., cash_flat=11., cash_proxy=11.,
                forecast_years=2)


def test_publication_clock_and_censored_reports():
    row = origin()
    doc = {"year_end": row["fiscal_end"]}
    data = reports()
    status, history = _history(SimpleNamespace(**row), data, doc)
    assert status == "accepted" and history.accession.tolist() == ["a", "b"]
    data.loc[0, "censor_from"] = row["day"]
    assert _history(SimpleNamespace(**row), data, doc)[1].accession.tolist() == ["b"]
    data.loc[1, "censor_from"] = row["day"]
    assert _history(SimpleNamespace(**row), data, doc)[1] is None
    row["day"] -= pd.Timedelta(days=1)
    assert _history(SimpleNamespace(**row), data, doc)[1] is None


def test_full_future_year_and_negative_observed_cash():
    data, r = reports(), origin()
    assert _forecast(r, data.iloc[:2]) == "forecast"
    assert r["revenue_forecast"] == pytest.approx(133.1)
    assert r["cash_forecast"] == pytest.approx(13.31)
    assert _error(r, data.iloc[:3])["status"] == "missing_or_ambiguous_full_year"
    result = _error(r, data)
    assert result["target_accession"] == "d"
    assert result["observed_cash"] == -3.
    assert result["model_scaled_abs"] == pytest.approx(16.31 / 11)
    assert result["flat_scaled_abs"] == pytest.approx(14 / 11)
    assert _error({**r, "day": result["target_start"]}, data)["status"] == "ineligible_target_clock"
    data.loc[3, "available_from"] = pd.Timestamp("2022-01-03")
    assert _error(r, data)["status"] == "ineligible_target_clock"


def test_missing_target_does_not_invent_a_cash_error():
    data, r = reports(), origin()
    _forecast(r, data.iloc[:2])
    data.loc[3, "cfo"] = np.nan
    e = _error(r, data)
    assert e["status"] == "incomplete_target" and "model_scaled_abs" not in e
    stats = _driver_errors([e])
    assert stats["revenue"]["pairs"] == 1
    assert stats["cfo"]["pairs"] == 0
    assert stats["margin"]["model_mae"] == pytest.approx(.05)


def test_incomplete_or_conflicting_debt_components():
    from decimal import Decimal

    assert "gross_debt" in FIELDS
    components = {"DebtCurrent": {Decimal(20)}}
    assert resolve("gross_debt", components)[:2] == (None, "missing")
    components["LongTermDebtNoncurrent"] = {Decimal(80)}
    assert resolve("gross_debt", components)[:2] == (100., "derived")
    components["DebtLongtermAndShorttermCombinedAmount"] = {Decimal(101)}
    assert resolve("gross_debt", components)[:2] == (None, "ambiguous")


def financing():
    r = dict.fromkeys(NUMERIC)
    r.update(cash_proxy=10., net_borrowing=-3., tax=5., pretax=20., interest=4.,
             gross_debt=100., cash=30., share_count=20., market_cap=300.,
             equity_cost=.08, growth=.02)
    return r


def test_claims_weights_and_equity_bridge_are_distinct():
    r = financing()
    r["capital_status"] = capital(r, 60.)
    assert r["fcff"] == 13. and r["fcfe"] == 7.
    assert r["debt_cost"] == pytest.approx(.05)
    assert r["debt_weight"] == pytest.approx(.25)
    assert r["wacc"] == pytest.approx(.069375)
    for path in ("fcff", "fcfe"):
        state, cases = prices(r, path, np.array([-1., 0., 1.]))
        assert state == "priced" and len(cases) == 3
    # Equal explicit and terminal growth collapse the cash stream to a perpetuity.
    assert r["fcff_per_share"] == pytest.approx((13 * 1.02 / .049375 - 70) / 20)
    assert r["fcfe_per_share"] == pytest.approx(7 * 1.02 / .06 / 20)
    assert (r["fcff_reverse_target"], r["fcfe_reverse_target"]) == (370., 300.)


@pytest.mark.parametrize("missing", ["pretax", "tax", "interest", "cash", "gross_debt"])
def test_missing_firm_inputs_do_not_block_observed_equity_flow(missing):
    r = financing()
    r[missing] = None
    r["capital_status"] = capital(r, 60.)
    assert prices(r, "fcff", np.zeros(1))[1] == []
    assert prices(r, "fcfe", np.zeros(1))[0] == "priced"


def test_absent_net_borrowing_is_not_zero():
    r = financing()
    r["net_borrowing"] = None
    r["capital_status"] = capital(r, 60.)
    assert r["fcfe"] is None
    assert prices(r, "fcfe", np.zeros(1))[1] == []
    assert prices(r, "fcff", np.zeros(1))[0] == "priced"


def test_unstable_terminal_spread_suppresses_interval_and_counts_exclusion():
    r = financing()
    key = {k: origin()[k] for k in KEY}
    r.update(key, equity_cost=.025)
    r["capital_status"] = capital(r, 60.)
    state, cases = prices(r, "fcfe", np.zeros(1))
    assert state == "priced" and cases[2]["status"] == "inadmissible"
    assert r["fcfe_p50"] is None
    s = pd.DataFrame([{**key, **case} for case in cases])
    result = _sensitivity(pd.DataFrame([r]), s, "fcfe")
    assert result["down_100bp"]["excluded"] == 1 and result["up_100bp"]["n"] == 1
    with pytest.raises(ValueError, match="inadmissible endpoint"):
        _sensitivity(pd.DataFrame([dict(r, fcfe_p05=1., fcfe_p50=2., fcfe_p95=3.)]), s, "fcfe")


def test_paired_diagnostic_rejects_corrupted_error():
    data, r = reports(), origin()
    _forecast(r, data.iloc[:2])
    p = pd.DataFrame([{**r, **_error(r, data)}])
    assert _paired(p)["higher_error"] == 1
    with pytest.raises(ValueError, match="stored error"):
        _paired(p.assign(model_scaled_abs=0.))


def test_market_estimation_excludes_quote_day_and_rejects_missing_history():
    days = pd.bdate_range("2015-01-05", periods=254)
    x = np.tile([-.01, .01], 127)
    price = np.cumprod(1 + 1.5 * x)
    price[-1] = np.nan
    row = SimpleNamespace(day=days[-1], security_id="sample")
    with duckdb.connect() as db:
        db.register("calendar", pd.DataFrame(dict(day=days)))
        db.register("daily", pd.DataFrame(dict(day=days, security_id="sample", archive_adjusted=price)))
        db.register("ff_ff5_daily", pd.DataFrame({"date": days, "Mkt-RF": x, "RF": 0.}))
        result = market(db, row)
        assert result["equity_cost"] == pytest.approx(.075)
        assert result["prices_through"] == days[-2]
        row.day = days[-2]
        assert market(db, row)["market_status"] == "short_or_ambiguous_history"
