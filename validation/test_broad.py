"""Synthetic coverage tests. No private databases are required."""

import numpy as np
import pandas as pd
from research.panel.broad import active_at, classify, known_issuers


def test_pre_filing_only_and_historical_collision():
    price = pd.Timestamp("2018-06-29")
    public = pd.Timestamp("2018-08-15")
    cols = dict(
        eligible_date=True,
        available_after=pd.Timestamp("2018-02-05"),
        form="10-K",
        fp="FY",
        accession="A",
        cik="1",
        instance_hint="TEST",
        countryinc="US",
        nciks="1",
        ambiguous=False,
        sic2="23",
        key="TESTCO",
        period=pd.Timestamp("2017-12-31"),
    )

    def check(**override):
        return known_issuers(
            pd.DataFrame([cols, dict(cols, accession="B") | override]), price, public
        )

    assert check(available_after=price, period=price).accession.tolist() == ["A"]
    assert check(available_after=public, form="10-K/A").accession.tolist() == ["A"]
    assert check(available_after=price, form="10-K/A").empty
    assert check(
        cik="2", key="DIFFERENT", available_after=public
    ).accession.tolist() == ["A"]
    assert check(cik="2", key="DIFFERENT", available_after=price).empty
    assert check(
        cik="2", instance_hint="OTHER", available_after=pd.Timestamp("2018-04-04")
    ).empty


def test_index_dates_inclusive():
    spans = pd.DataFrame(
        dict(
            ticker=["IN", "OUT", "LATER"],
            start_date=pd.to_datetime(["2018-01-01", "2018-01-01", "2018-11-01"]),
            end_date=pd.to_datetime(["2018-06-29", "2018-06-28", None]),
        )
    )
    assert active_at(spans, pd.Timestamp("2018-06-29")) == {"IN"}
    assert active_at(spans, pd.Timestamp("2019-01-01")) == {"LATER"}


def test_missing_vendor_never_excludes_or_sizes():
    base = dict(
        manager_shares=100000,
        value_usd=2000000,
        shares=20000000,
        shares_invalid=False,
        shares_date="2019-09-30",
        period="2019-09-30",
        assets=200000000,
        equity=50000000,
        fcf_proxy=-10000000,
    )
    f = classify(pd.DataFrame([dict(base, close=z) for z in [np.nan, 20.0, 10.0]]))
    assert f.price_audit.tolist() == ["missing", "within_2c", "outside_2c"]
    assert f.cap_proxy.eq(400000000).all() and f.size_band.eq("300m_to_2b").all()
    assert f.book_to_cap_proxy.eq(0.125).all() and f.fcf_to_cap_proxy.eq(-0.025).all()
    bad = classify(
        pd.DataFrame([dict(base, close=20.0, shares=z) for z in [np.nan, 2000, 9e13]])
    )
    assert bad.size_status.tolist() == [
        "shares_unavailable",
        "manager_exceeds_total",
        "shares_scale",
    ]
    assert bad.cap_proxy.isna().all() and bad.size_band.eq("unknown").all()
