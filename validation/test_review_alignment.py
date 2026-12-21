"""Release-independent fixtures for the historical overlap audit."""

import duckdb
import numpy as np
import pandas as pd
import pytest

from research.data.cohort import _bounded, _candidate_coverage, _driver_clock, _windows


def test_amendment_never_resurrects_older_original():
    dates = pd.to_datetime
    filings = pd.DataFrame({
        "cik": ["01", "01"],
        "accession": ["a", "b"],
        "accepted": dates(["2014-01-03", "2015-01-05"]),
        "filed": dates(["2014-01-03", "2015-01-05"]),
        "available_from": dates(["2014-01-06", "2015-01-06"]),
        "fiscal_end": dates(["2013-12-31", "2014-12-31"]),
        "censor_from": dates([None, "2015-01-08"]),
    })
    q = pd.DataFrame({
        "row_id": range(7),
        "cik": ["01"] * 6 + ["02"],
        "accession": ["b", "b", "b", "a", "b", "a", "a"],
        "day": dates(["2015-01-05", "2015-01-06", "2015-01-08", "2015-01-08",
                      "2015-01-07", "2015-01-05", "2015-01-05"]),
        "annual_replaced": [False] * 4 + [True, False, False],
    })
    got = _driver_clock(q, filings)
    assert got.dated_driver.tolist() == [False, True, False, False, False, True, False]
    assert got.loc[3, "live_accession"] and not got.loc[3, "latest_live"]
    with pytest.raises(ValueError, match="ambiguous"):
        _driver_clock(q, pd.concat([filings, filings]))


def test_bounded_requires_priced_and_finite_ordered_support():
    data = pd.DataFrame({
        "fcff_status": ["priced"] * 4 + ["unpriced"],
        "fcff_interval_status": "conditional_scenarios",
        "fcff_per_share": 5.,
        "fcff_p05": [1., 6., 1., np.nan, 1.],
        "fcff_p50": 5.,
        "fcff_p95": [8., 8., np.inf, 8., 8.],
    })
    assert _bounded(data, "fcff").tolist() == [True, False, False, False, False]


def fixture():
    # The calendar index comes from SQL in production. This fixture isolates
    # gates on the exact 127 marks with a known half-dollar daily increment.
    marks = pd.bdate_range("2016-01-01", periods=128)
    path = pd.DataFrame({
        "row_id": 4, "day": marks[:-1], "as_of": marks[-1], "adjusted": 50 + np.arange(127) / 2,
        "session_offset": np.arange(-126, 1), "active_accession": "a", "cusip": "123456789",
        "share_class": "COM", "manager_filing": "m", "linked_day": True, "live_class": True,
        "live_issuer": True, "market_return": .001, "price": 70.,
    })
    orig = pd.DataFrame([dict(row_id=4, day=marks[-2], accession="a", price=70.,
                             dated_driver=True, bounded_forecast=True)])
    return path, orig


def test_expected_window_includes_anchor_excludes_predecessor_return():
    path, orig = fixture()
    path.loc[0, "market_return"] = np.nan
    y, series = _windows(path, orig)
    assert y.screened_chain.item()
    assert y.paired_sessions.item() == 126
    assert series.stock_return.iloc[1] == pytest.approx(.01)
    assert pd.isna(series.stock_return.iloc[0])
    assert series.stock_return.iloc[-1] == pytest.approx(113 / 112.5 - 1)


@pytest.mark.parametrize(("field", "idx"), [("adjusted", 0), ("adjusted", 42), ("market_return", 126)])
def test_no_fill_or_substitution(field, idx):
    path, orig = fixture()
    path.loc[idx, field] = np.nan
    assert not _windows(path, orig)[0].complete_126.item()
    assert not _windows(path.drop(index=idx), orig)[0].complete_126.item()


def test_midwindow_identity_change_and_vendor_gap_are_separate():
    path, orig = fixture()
    path.loc[7, "cusip"] = "987654321"
    y, _ = _windows(path, orig)
    assert y.quality_126.item() and not y.same_class_126.item()
    assert not y.provisional_chain.item()
    path, orig = fixture()
    path.loc[88, "linked_day"] = False
    y, _ = _windows(path, orig)
    assert y.linked_sessions.item() == 125 and y.provisional_chain.item()
    assert not y.screened_chain.item()
    with pytest.raises(ValueError, match="ambiguous"):
        _windows(pd.concat([path, path.iloc[[3]]]), orig)


def test_historical_class_requires_active_spell_current_notice_and_exact_cusip():
    # A later index identity and a future filing cannot repair an older link.
    with duckdb.connect() as db:
        db.execute("""
            create table cohort_origins as select 1 row_id,1 origin,'i' cik,'X' cusip,
              'COM' share_class,'i:X' candidate_id,date '2015-05-04' as day,'a' accession;
            create view quarters_data as select *,day as first_session from cohort_origins;
            create view candidate_days as select *,day as first_session,
              'matched' quality_reason,.01 total_return from cohort_origins;
            create view schedule as select day,1 seq from cohort_origins;
            create view ff_ff5_daily as select day as date,.01 "Mkt-RF",0. RF from cohort_origins;
            create table identities as select 's' security_id,cik,accession,false collision,
              day+1 start_date,null::date end_date,day-2 available_after from cohort_origins;
            create table notices as select 's' security_id,cik,'Z' cusip,share_class,
              day-40 as mark,day-1 as disclosed,null::date expires,.01 mark_error_usd,1 reports
              from cohort_origins;
        """)
        assert not _candidate_coverage(db).active_spell.item()
        db.execute("update identities set start_date=date '2015-05-04'")
        assert not _candidate_coverage(db).same_class.item()
        db.execute("update notices set cusip='X', disclosed=date '2015-05-04'")
        assert not _candidate_coverage(db).same_class.item()
        db.execute("update notices set disclosed=date '2015-05-01'")
        covered = _candidate_coverage(db)
        assert covered.same_class.item() and not covered.complete_126.item()
        db.execute("update notices set expires=date '2015-05-04'")
        assert not _candidate_coverage(db).same_class.item()
