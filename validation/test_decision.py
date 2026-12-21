"""Synthetic evidence regressions, no private inputs required."""

import numpy as np
import pandas as pd
import pytest
from research.core.activity import activity, holdings, compare
from research.core.business import business, CFO, CAPEX, implied_growth
from research.core.decision import screen


def test_bigger_volume_does_not_identify_buyer():
    f = pd.DataFrame(
        dict(close=np.linspace(105, 100, 80), volume=[10] * 60 + [30] * 20)
    )
    a = activity(f, f.close)
    assert a["high_activity"] and a["decline"]
    assert a["net_flow"] is a["sentiment_direction"] is a["bid_ask_spread"] is None
    f.loc[79, "volume"] = 0
    with pytest.raises(ValueError):
        activity(f, f.close)


def test_no_inference_without_declines():
    dates = pd.bdate_range("2022-05-01", "2024-12-31")
    f = pd.DataFrame(
        dict(open=100.0, close=100.0, dividend=0.0, split_ratio=0.0, volume=100.0),
        index=dates,
    )
    result, events = compare({s: f for s in "ABC"})
    assert (
        len(events) == 72
        and result["difference"] is None
        and result["interval"] is None
    )


def test_release_cutoff_and_integrity(tmp_path):
    (tmp_path / "q2").write_bytes(b"wrong file")
    assert holdings(tmp_path, "2024-08-13T19:07:56+00:00")["AAPL"] == []
    with pytest.raises(ValueError):
        holdings(tmp_path, "2024-08-13T19:07:57+00:00")


def test_flat_perpetuity():
    assert implied_growth(10, 100, 0.10, 0) == pytest.approx(0, abs=1e-10)
    assert implied_growth(-10, 100, 0.1) is None
    with pytest.raises(ValueError):
        implied_growth(1, 10, 0.02, 0.025)


def test_flags_are_independent():
    c = dict(ttm_cash_proxy=-1, ttm_net_income=10, current_ratio=0.9, conversion=0.7)
    m = dict(decline=True, high_activity=True)
    flags = screen(c, m, None, False, np.zeros(5))
    assert (
        "nonpositive_cash_proxy" in flags
        and "insufficient_manager_disclosures" in flags
    )
    assert "missing_external_checks" in flags and "operating_cash_below_income" in flags


def test_annual_plus_current_minus_comparative():
    # Synthetic company, last quarter is unknown one second before acceptance.
    recent = dict(
        accessionNumber=["A", "B"],
        form=["10-K", "10-Q"],
        filingDate=["2023-08-01", "2023-10-31"],
        primaryDocument=["a", "b"],
        acceptanceDateTime=["2023-08-01T20:00:00Z", "2023-10-31T21:00:01Z"],
    )

    def fact(i, end, v, start=None):
        row = dict(
            accn="AB"[i],
            form=recent["form"][i],
            filed=recent["filingDate"][i],
            end=end,
            val=v,
        )
        if start:
            row["start"] = start
        return row

    def tag(v):
        return {"units": {"USD": v}}

    gaap = {
        k: tag(
            [
                fact(0, "2023-06-30", a, "2022-07-01"),
                fact(1, "2023-09-30", b, "2023-07-01"),
                fact(1, "2022-09-30", c, "2022-07-01"),
            ]
        )
        for k, a, b, c in [
            (CFO, 100, 40, 25),
            (CAPEX, 10, 7, 4),
            ("NetIncomeLoss", 80, 20, 17),
        ]
    }
    for k in (
        "CashAndCashEquivalentsAtCarryingValue",
        "AssetsCurrent",
        "LiabilitiesCurrent",
    ):
        gaap[k] = tag([fact(0, "2023-06-30", 10), fact(1, "2023-09-30", 12)])
    dei = {
        "EntityCommonStockSharesOutstanding": {
            "units": {"shares": [fact(0, "2023-07-01", 100)]}
        }
    }

    def load(name):
        return dict(
            cik=789019, filings=dict(recent=recent), facts={"us-gaap": gaap, "dei": dei}
        )

    assert (
        business("MSFT", load, "2023-10-31T21:00:00+00:00", 10)["ttm_cash_proxy"] == 90
    )
    assert (
        business("MSFT", load, "2023-10-31T21:00:01+00:00", 10)["ttm_cash_proxy"] == 102
    )
    gaap[CAPEX]["units"]["USD"].pop()
    with pytest.raises(ValueError):
        business("MSFT", load, "2023-10-31T21:00:01+00:00", 10)
