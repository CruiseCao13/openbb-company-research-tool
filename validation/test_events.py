"""Targeted case checks rely only on the public event index."""

from datetime import datetime, timezone
import pytest
from research.panel.events import load_events, CSV


def test_security_identity_and_coverage():
    rows = load_events()
    assert len(rows) == 24
    assert len({r["security_id"] for r in rows}) == 12
    assert len({r["cik"] for r in rows}) == 11
    assert len({r["security_id"] for r in rows if r["cik"] == "0000031235"}) == 2
    assert {r["ticker"] for r in rows if r["event_type"] == "delisting"} == {
        "TCCO",
        "CHK",
        "EK",
        "HTZ",
    }
    assert {r["ticker"] for r in rows if not r["event_date"]} == {"SHLD", "WIN"}
    assert {
        (r["ticker"], r["next_ticker"])
        for r in rows
        if r["event_type"] == "symbol_change"
    } == {("PCLN", "BKNG")}


def test_disclosure_lag():
    rows = load_events(as_of=datetime(2012, 2, 20, tzinfo=timezone.utc))
    assert not rows
    rows = load_events(as_of=datetime(2012, 3, 1, tzinfo=timezone.utc))
    assert {r["event_type"] for r in rows} == {"chapter11", "suspension", "delisting"}
    with pytest.raises(ValueError):
        load_events(as_of=datetime(2020, 1, 1))


def test_invalid_provenance(tmp_path):
    p = tmp_path / "edited.csv"
    p.write_text(
        CSV.read_text().replace("https://www.sec.gov/", "https://example.com/", 1)
    )
    with pytest.raises(ValueError):
        load_events(path=p)
