"""Small arithmetic fixtures, with optional validation against the private review."""

import json
import os
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

from research.data.discrepancies import _passive_path, attrition_bounds


def test_stress_and_tipping_never_relabel():
    returns = np.array([0.4, -0.1, np.nan])
    stats = attrition_bounds(returns)
    assert stats["observed_mean"] == pytest.approx(0.15)
    assert stats["missing_mean_for_zero"] == pytest.approx(-0.3)
    assert stats["lower_mean_at_total_loss"] == pytest.approx(-0.7 / 3)
    assert stats["fraction_losing_bounds"] == pytest.approx([1 / 3, 2 / 3])
    assert stats["upper_mean"] is None and np.isnan(returns[2])


def test_missing_and_invalid_bounds():
    assert attrition_bounds([np.nan])["observed_mean"] is None
    assert attrition_bounds([0.02])["missing_mean_for_zero"] is None
    for bad in ([], [np.inf], [-1.1]):
        with pytest.raises(ValueError):
            attrition_bounds(bad)


def _path():
    block = pd.DataFrame(
        {
            "session_offset": range(22),
            "day": pd.date_range("2001-01-01", periods=22),
            "mark_status": "observed",
            "quality_reason": "expired_document",
            "event_status": "no_cash_record",
            "price_gap_bp": 5.0,
            "distribution_gap_bp": 5.0,
            "cash": np.nan,
            "close": 100.0,
        }
    )
    block.loc[0, "quality_reason"] = "matched"
    block.loc[[0, 10], "cash"] = 1.0
    block.loc[[0, 10], "event_status"] = "cash_record"
    block.loc[21, "close"] = 110.0
    return block


def test_excludes_anchor_dividend_and_reinvests():
    x = _path()
    assert _passive_path(x) == pytest.approx(1.01 * 1.1 - 1)
    assert _passive_path(x.drop(index=6)) is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("price_gap_bp", 5.0001),
        ("distribution_gap_bp", np.nan),
        ("event_status", "factor_quarantine"),
        ("mark_status", "notional_gap"),
        ("quality_reason", "identity_change"),
        ("close", np.inf),
    ],
)
def test_other_failures_stay_quarantined(field, value):
    x = _path()
    x.loc[15, field] = value
    assert _passive_path(x) is None


@pytest.mark.skipif(
    not os.environ.get("OPENBB_GAP_ROOT"), reason="private archive required"
)
def test_private_keyed_evidence_and_independent_cash_product():
    root = Path(os.environ["OPENBB_GAP_ROOT"])
    output = root / "link/gaps"
    summary = json.loads((output / "summary.json").read_text())
    with duckdb.connect() as db:
        for name, path in {
            "r": output / "origins.parquet",
            "a": output / "material.parquet",
            "q": root / "next/quality/daily.parquet",
            "l": root / "next/catalog/labels.parquet",
            "d": root / "next/cohort/daily.parquet",
            "p": root / "next/inputs/priceslab/stock_prices.parquet",
            "t": output / "terminals.parquet",
        }.items():
            db.read_parquet(str(path)).create_view(name)
        assert db.sql("""
            select count(*) from a full outer join (select * from q where unresolved_material) b
              using(security_id,date) where a.ticker is null or b.ticker is null or not a.quarantine
              or a.adjusted_day
        """).fetchone() == (0,)
        assert db.sql("""
            select count(*) from l full outer join r using(origin)
            where l.cik is null or r.cik is null or l.reinvested_return is distinct from r.reinvested_return
                or (r.ownership_sensitivity is not null and
                    (l.reinvested_return is not null or r.later_date<=r.outcome_end
                    or r.first_outcome_gap!='expired_document' or not r.ownership_candidate))
        """).fetchone() == (0,)
        # Independent end/start * product of cash yield factors, anchored at close.
        n, valid, gap = db.sql("""
            with paths as (
                select r.origin, r.ownership_sensitivity,
                    first(p.close::double order by d.day desc)/first(p.close::double order by d.day)*
                    product(case when d.session_offset>0 then 1+coalesce(d.cash,0)/p.close else 1 end)-1 as direct,
                    count(*) as days
                from r join d using(origin) join p on p.symbol=d.ticker and p.report_date::date=d.day
                where r.ownership_sensitivity is not null and d.session_offset>=0
                group by 1,2
            ) select count(*),countif(days=22),max(abs(direct-ownership_sensitivity)) from paths
        """).fetchone()
        assert n == valid == summary["attrition"]["passive_only"] and gap < 1e-12
        assert db.sql(
            "select count(gross_exit_return),sum(possible_marks) from t"
        ).fetchone() == (0, 0)
