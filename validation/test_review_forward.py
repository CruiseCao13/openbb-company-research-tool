"""Offline clock, issuer and append-only fixtures. Never contact a provider."""

import json
from hashlib import sha256

import numpy as np
import pandas as pd
import pytest

from research.decision import forward as f


CAPTURE = pd.Timestamp("2026-12-21T04:09:05Z")
MATURED = pd.Timestamp("2027-01-22T22:00:00Z")


def fixture(window):
    meta = dict(symbol="WHR", exchangeName="NYQ", fullExchangeName="NYSE", currency="USD",
                instrumentType="EQUITY", exchangeTimezoneName="America/New_York",
                longName="Whirlpool Corporation", dataGranularity="1d",
                regularMarketTime=int(window.close.iloc[126].timestamp()))
    data = dict(meta=meta, timestamp=[int(d.timestamp()) for d in window.open.iloc[:127]],
                indicators={"adjclose": [{"adjclose": [10.] * 127}]})
    return {
        "WHR.json": {"chart": {"error": None, "result": [data]}},
        "SEC.json": {"cik": "0000106640", "tickers": ["WHR-PA", "WHR"],
                     "exchanges": ["NYSE", "NYSE"]},
    }


def archive(path, stamp, start=None):
    for name, doc in fixture(f._window(stamp)).items():
        raw = json.dumps(doc).encode()
        receipt = dict(method="GET", url=f.SOURCES[name], final_url=f.SOURCES[name], status=200,
                       requested=(start or stamp).isoformat(), finished=stamp.isoformat(),
                       bytes=len(raw), sha256=sha256(raw).hexdigest())
        (path / name).write_bytes(raw)
        f._write(path / (name + ".request.json"), receipt)


def test_full_nyse_window_and_next_close():
    w = f._window(CAPTURE)
    assert w.open.iloc[0] == pd.Timestamp("2026-06-22T13:30:00Z")
    assert w.close.iloc[126] == pd.Timestamp("2026-12-18T21:00:00Z")
    assert w.close.iloc[127] == pd.Timestamp("2026-12-21T21:00:00Z")
    assert w.close.iloc[148] == pd.Timestamp("2027-01-22T21:00:00Z")
    with pytest.raises(ValueError, match="outside"):
        f._window(w.open.iloc[127])
    with pytest.raises(ValueError, match="UTC"):
        f._time("2026-12-18T16:00:00")


@pytest.mark.parametrize("problem", ["preferred", "wrong_cik", "missing_day", "gap", "stale"])
def test_exclude_incomplete_or_wrong_security(problem):
    w = f._window(CAPTURE)
    docs = fixture(w)
    quote = docs["WHR.json"]["chart"]["result"][0]
    if problem == "preferred":
        quote["meta"]["symbol"] = "WHR-PA"
    elif problem == "wrong_cik":
        docs["SEC.json"]["cik"] = "0000000001"
    elif problem == "missing_day":
        quote["timestamp"].pop(10)
    elif problem == "gap":
        quote["indicators"]["adjclose"][0]["adjclose"][33] = None
    else:
        quote["meta"]["regularMarketTime"] -= 86400
    with pytest.raises(ValueError):
        f._series(docs, w, CAPTURE)


def test_timestamp_and_hash_rejection(tmp_path):
    archive(tmp_path, CAPTURE, f.FREEZE)
    with pytest.raises(ValueError, match="receipt_clock"):
        f._read(tmp_path, f._window(CAPTURE), CAPTURE, {})
    path = tmp_path / "changed"
    path.mkdir()
    archive(path, CAPTURE)
    (path / "SEC.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="input_digest"):
        f._read(path, f._window(CAPTURE), CAPTURE, {})


def test_equal_blocks_and_maturation():
    history = pd.Series(np.full(127, 10.))
    history.iloc[::21] = [10., 11., 10., 10., 9., 8., 7.]
    forecast = f._forecast(history)
    assert forecast["losses"] == 4 and forecast["loss_frequency"] == pytest.approx(4 / 6)
    origin = dict(signal=f.FIRST, reference="2026-12-21", maturity="2027-01-22",
                  forecast=forecast, outcomes=[])
    w = f._window(MATURED)
    future = f._series(fixture(w), w, MATURED)
    assert f._outcomes([origin], future, "2027-01-21") == []
    assert f._outcomes([origin], None, "2027-01-22")[0]["status"] == "OUTCOME_MISSING"
    flat = f._outcomes([origin], future, "2027-01-22")[0]
    assert flat["loss"] == 0 and flat["brier"] == pytest.approx(4 / 9)
    future.iloc[-1] = 9.
    loss = f._outcomes([origin], future, "2027-01-22")[0]
    assert loss["loss"] == 1 and loss["improvement"] == pytest.approx(.25 - 1 / 9)
    assert f._outcomes([origin, dict(signal="2027-01-22", forecast=None, outcomes=[loss])],
                       future, "2027-01-22") == []


def test_chain_no_backfill_or_duplicate_score(tmp_path, monkeypatch):
    archive(tmp_path, CAPTURE)
    monkeypatch.setattr(f, "_now", lambda: CAPTURE)
    # Replacement fixture prevents any live traffic even on a CLI regression.
    monkeypatch.setattr(f, "_fetch", lambda folder, contact: archive(folder, MATURED))
    args = ["--ledger", str(tmp_path)]
    assert f.main(["register-first", *args]) == 0
    first = (tmp_path / "record.json").read_bytes()
    head = sha256(first).hexdigest()
    record = json.loads(first)
    assert record["comparison"]["pairs"] == 0 and record["outcomes"] == []
    with pytest.raises(SystemExit):
        f.main(["register-first", *args])
    with pytest.raises(ValueError, match="head"):
        f._history(tmp_path, "0" * 64)
    monkeypatch.setattr(f, "_now", lambda: MATURED)
    capture = ["capture", *args, "--head", head, "--contact", "fixture"]
    (tmp_path / "2026-12-22").mkdir()  # interrupted capture with no forecast
    assert f.main(capture) == 0
    assert (tmp_path / "record.json").read_bytes() == first
    second = (tmp_path / "2027-01-22" / "record.json").read_bytes()
    ledger = f._history(tmp_path, sha256(second).hexdigest())
    assert len(ledger) == 2 and ledger[-1]["comparison"]["pairs"] == 1
    assert len(ledger[-1]["missed_signals"]) == 21
    with pytest.raises(ValueError, match="head"):
        f.main(capture)
    with pytest.raises(FileExistsError):
        f._write(tmp_path / "record.json", record)
    (tmp_path / "SEC.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="changed prior input"):
        f._history(tmp_path, sha256(second).hexdigest())
