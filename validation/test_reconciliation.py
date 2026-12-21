"""Unit tests on metric boundaries, independent of licensed data."""

from datetime import date

import duckdb
import pandas as pd
import pytest
from research.panel.reconciliation import LIMITS, classify, monthly


def score(*overrides):
    """Create diagnostics fixtures for the SQL classifier, never market inputs."""
    record = dict.fromkeys(
        [
            "iex_with_factor_bp",
            "second_split_error_bp",
            "implied_distribution",
            "prev_vol",
            "next_vol",
            "before_close",
            "after_close",
            "before_ratio",
            "after_ratio",
            "before_implied",
            "after_implied",
            "before_div",
            "after_div",
            "prev_factor",
            "next_factor",
            "prev_diff",
        ],
        None,
    )
    record.update(
        dict.fromkeys(
            [
                "i_close",
                "y_close",
                "h_close",
                "m_close",
                "y_adj_close",
                "i_volume",
                "y_volume",
                "h_volume",
                "level_ratio",
            ],
            1.0,
        )
    )
    record.update(
        security_id="x",
        ticker="X",
        date=date(2001, 1, 1),
        cik="1",
        cusip="2",
        disclosed=None,
        expiry=None,
        mark=None,
        prior_link=True,
        collision=False,
        ambiguous_link=False,
        filing_event=None,
        d_amount=None,
        s_split_factor=None,
        split_ratio=None,
        n_cross=0,
        n_comparable=10,
        recomputed=0.0,
        r_y_adj_close=0.0,
        r_m_close=0.0,
    )
    record.update(dict.fromkeys(LIMITS, 0.0))
    rows = [record | item for item in overrides]
    with duckdb.connect() as db:
        db.register("tests", pd.DataFrame(rows))
        return classify(db).df()


def test_complete_at_limit_vs_incomplete_vs_blocked():
    out = score(
        LIMITS,
        {"volume_rel": None},
        {"collision": True},
        {"prior_link": False},
        {"s_split_factor": "2:1", "split_ratio": 2},
        {"d_amount": 0},
        {"h_volume": 0},
    )
    assert out.strict_day.tolist() == [True, False, False, True, False, False, False]
    assert out.linked_day.tolist() == [True, False, False, False, False, False, False]
    assert out.category[1] == "incomplete_no_observed_gap"
    assert not out.disputed.any()


def test_priority_preserves_all_breaches():
    out = score(
        {k: v * 2 for k, v in LIMITS.items()} | {"collision": True, "d_amount": 1},
        {"d_amount": 0.1, "reinvest_bp": 6},
        {"price_bp": 7, "prev_diff": 0.02},
        {"ohlc_usd": 1, "close_usd": 1, "before_close": 1, "prev_vol": 1},
    )
    assert set(out.failed[0]) == set(LIMITS)
    assert out.category.tolist() == [
        "identity_conflict",
        "dividend_convention_candidate",
        "prior_price_carry",
        "possible_quote_day_shift",
    ]
    assert not out.strict_day.any()


def test_compound_cash_and_exclude_partial_months():
    with duckdb.connect() as db:
        db.execute("""create temp table calendar as select * from (values(date '2001-01-02'),(date '2001-01-03')) t(day);
        create temp table checked as select * from (values
            (1,'X',date '2001-01-02',.10,.10,.10,true,true,.01),
            (1,'X',date '2001-01-03',-.10,-.10,-.11,true,false,null),
            (2,'Y',date '2001-01-02',.10,.10,.10,true,true,null),
            (3,'Z',date '2001-01-02',.10,.10,.10,true,true,null),
            (3,'Z',date '2001-01-03',null,.10,.10,true,true,null)
            )t(security_id,ticker,date,reinvested,r_y_adj_close,r_m_close,strict_day,linked_day,d_amount)""")
        out = monthly(db).df()
        assert out.ticker.tolist() == ["X"]
        assert out.cash_days[0] == 1 and out.strict_month[0] and not out.linked_month[0]
        assert out.reinvested_return[0] == pytest.approx(-0.01)
        assert out.yahoo_gap_bp[0] == 0
        assert out.other_gap_bp[0] == pytest.approx(110)
