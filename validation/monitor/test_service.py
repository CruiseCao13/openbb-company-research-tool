"""Disposable client permissions, decision freeze and historical-window accounting."""
from pathlib import Path
import sqlite3
import pytest

pytest.importorskip("mcp")
pytest.importorskip("exchange_calendars")
from openbb_company_research_tool.monitor import service, store, forward


def test_permission_immutability_and_paired_windows(tmp_path,monkeypatch):
    tickers = ("AAA","BBB","IDX")
    cfg = dict(companies=dict.fromkeys(tickers,{}),benchmark="IDX")
    path = tmp_path/"dummy.db"
    db = store.connect(path)
    with db:
        for ticker in tickers:
            store.append(db,"research_snapshots",ticker,"snapshot",dict(quote={"date":"2020-01-01"}),"fixture")
    readonly = service.Research(path,cfg)
    inputs = dict(ticker="AAA",snapshot_id=readonly.get_company_snapshot("AAA")["snapshot_id"],
                  model="synthetic test",action="BUY",reason="unit test",horizon_sessions=1,
                  exposure=.25,round_trip_bps=10.,thesis="hypothesis",invalidation="fixture",
                  supporting=["fixture"],contrary=["contrary"])
    with pytest.raises(PermissionError):
        readonly.record_ai_decision(**inputs)
    writer = service.Research(path,cfg,allow_record=True)
    with pytest.raises(ValueError):
        writer.record_ai_decision(**(inputs|{"snapshot_id":"stale"}))
    monkeypatch.setattr(service,"now",lambda:"2020-01-02T16:00:00+00:00")
    result = writer.record_ai_decision(**inputs)
    assert result["status"]=="RECORDED"
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE ai_decisions SET payload='{}'")
    db.rollback()
    forward.settle(db,"AAA")
    assert not readonly.get_forward_results("AAA")["records"]
    with db:
        for ticker in tickers:
            for day, close in [("2020-01-03",100.),("2020-01-06",110.)]:
                store.append(db,"prices",ticker,day,dict(close=close,basis="split_adjusted",feed="test"),
                             "fixture",event=day)
        forward.settle(db,"AAA")
        forward.settle(db,"AAA")
    row, = readonly.get_forward_results("AAA")["records"]
    outcome = row["payload"]
    assert outcome["first"] == "2020-01-03" and outcome["last"]=="2020-01-06"
    assert outcome["decision_net"] == pytest.approx(.25*(.1-.001))
    assert len(outcome["comparisons"]) == 3
    db.close()
