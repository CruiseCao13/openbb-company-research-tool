"""Disposable stores, no private captures or live endpoints."""
import sqlite3
import pytest

pytest.importorskip("duckdb")
from openbb_company_research_tool.monitor import store, feeds, capture


def test_versions_and_restore(tmp_path):
    p = tmp_path/"a.db"
    db = store.connect(p)
    args = ("prices","TEST","day",{"close":2},"public fixture")
    with db:
        assert store.append(db,*args,collected="2020-01-02")
        assert not store.append(db,*args,collected="2020-01-03")
        assert store.append(db,*args[:3],{"close":3},args[-1],collected="2020-02-01")
    assert len(store.rows(db,"prices","TEST",10,True)) == 2
    assert store.rows(db,"prices","TEST",known_at="2020-01-31")[0]["payload"]["close"] == 2
    assert store.rows(db,"prices","TEST")[0]["payload"]["close"] == 3
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("DELETE FROM prices")
    db.rollback()
    db.close()
    store.copy_verified(p,tmp_path/"copy.db")
    store.copy_verified(tmp_path/"copy.db",tmp_path/"restored.db")
    with pytest.raises(FileExistsError):
        store.copy_verified(tmp_path/"copy.db",p)
    restored = store.connect(tmp_path/"restored.db",True)
    assert store.summary(restored)["counts"]["prices"] == 2
    with pytest.raises(sqlite3.OperationalError):
        restored.execute("INSERT INTO schedules(name) VALUES('test')")
    restored.close()


def test_shared_429_and_restart(tmp_path,monkeypatch):
    path = tmp_path/"x.db"
    db = store.connect(path)
    cfg = dict(companies={"AA":{},"BB":{}},minutes={"news":60})
    def limited(*args):
        raise feeds.HTTPError("fixture",429,"limited",{},None)
    monkeypatch.setattr(feeds,"news",limited)
    counts = feeds.refresh(db,cfg,["news"])
    assert counts["attempts"] == counts["failed"] == 1
    db.close()
    db = store.connect(path)
    assert feeds.refresh(db,cfg,["news"])["cached"] == 2
    db.close()


def test_units_and_ambiguity(tmp_path):
    db = store.connect(tmp_path/"a.db")
    body = ("0000000001","2021-01-01","A1","2021-02-01")
    capture.normalize(db,[body+("NetIncomeLoss",amount,unit,"10-K") for amount,unit in
                          [(500,"EUR"),(20,"USD"),(30,"USD")]]+
                      [body+("Assets",7,"USD","10-K")],{body[0]:"ABC"},"fixture")
    record = store.rows(db,"financial_statements","ABC")[0]
    assert record["payload"]["fields"] == {"assets":7}
    assert record["payload"]["ambiguous"] == ["NetIncomeLoss"]
    assert not store.rows(db,"financial_statements","ABC",known_at="2021-01-01")
    db.close()
