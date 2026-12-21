"""Independent synthetic fixtures for archive reconciliation."""

import duckdb
import pandas as pd
import pytest
from research.panel.checks import grid, differences, stats


def test_half_open_and_exclusions(tmp_path):
    path = tmp_path / "spans"
    path.write_text(
        "ticker,company,start_date,end_date\nDEMO,Demo,2013-01-02,2013-01-04\nNVDA,Exclude,2013-03-01,\n"
    )
    with duckdb.connect() as db:
        grid(db, path)
        assert db.sql(
            "select ticker,day(date) from panel order by date"
        ).fetchall() == [("DEMO", 2), ("DEMO", 3)]
    path.write_text(path.read_text() + "DEMO,Overlap,2013-01-03,2013-01-05\n")
    with duckdb.connect() as db, pytest.raises(ValueError, match="overlapping"):
        grid(db, path)


def fixture():
    d = pd.DataFrame(
        dict(
            date=pd.bdate_range("2016-01-04", periods=6),
            ticker="DEMO",
            start_date=[2015] * 5 + [2016],
            i_close=[100.0, 50.0, 49.0, None, 55.0, 55.0],
            y_close=[50.0, 50.0, 49.0, 52.0, 55.0, 55.0],
            m_close=[10.0, 10.0, 10.0, 10.0, 10.0, 10.0],
            y_adj_close=[49.0, 49.0, 49.0, 49.0, 49.0, 49.0],
            h_close=[50.0, 50.0, 49.0, 52.0, 55.0, 55.0],
            d_amount=[None, None, 1.0, None, None, None],
            s_split_factor=[None, "2:1", None, None, None, None],
            y_volume=[10.0, 0.0, 100.0, 1.0, 100.0, 10.0],
            i_volume=[10.0, 10.0, 101.0, 1.0, 0.0, 10.0],
        )
    )
    for field in ["open", "high", "low"]:
        for name in ["i_", "y_"]:
            d[name + field] = d[name + "close"]
    return d


def test_actions_gaps_and_spells():
    with duckdb.connect() as db:
        db.register("joined", fixture())
        d = differences(db).order("date").df()
        assert d.loc[1, "price_bp"] == 5000
        assert d.loc[1, "iex_with_factor_bp"] == 0
        assert d.loc[1, "second_split_error_bp"] == 10000
        assert d.loc[2, "reinvest_bp"] == d.loc[2, "previous_bp"] == 0
        assert d.loc[3:5, "price_bp"].isna().all()
        assert pd.isna(d.loc[5, "adjusted_bp"])
        assert pd.isna(d.loc[1, "volume_rel"])
        db.register("audit", d)
        x = stats(db, "price_bp", 5)
        assert (x["available"], x["within"], x["outside"]) == (2, 1, 1)
