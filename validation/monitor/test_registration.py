"""No network. Real XNYS calendar, synthetic quotes and clock."""
import json
from pathlib import Path

import pandas as pd
import pytest

from openbb_company_research_tool.monitor import panel, registration

CFG = json.loads((Path(__file__).resolve().parents[2]/"examples/probability-watchlist.json").read_text())
ORIGIN = "2025-01-31"


def snapshot(root, day, monkeypatch, *, gap=(), zero=(), outcome=False):
    grid = panel._grid(day)
    now = (grid.close.iloc[-23] + pd.Timedelta(hours=1)).isoformat()
    monkeypatch.setattr(panel, "now", lambda: now)
    monkeypatch.setattr(panel.time, "sleep", lambda _: None)
    def fake(url):
        ticker = url.split("/")[-1].split("?")[0]
        times = [int(t.timestamp()) for t in grid.open.iloc[:-22]]
        price = [100.] * len(times)
        if outcome:
            price[-1] = 90. if ticker != "SPY" else 105.
        if ticker in gap:
            price[-1] = None
        meta = dict(symbol=ticker, currency="USD", exchangeName="NYQ", dataGranularity="1d",
                    exchangeTimezoneName="America/New_York",
                    instrumentType="ETF" if ticker == "SPY" else "EQUITY",
                    regularMarketTime=int(grid.close.iloc[-23].timestamp()))
        item = dict(meta=meta, timestamp=times, indicators=dict(quote=[dict(close=price)]))
        if ticker in zero:
            item["events"] = {"dividends": {"0": {"amount": 0., "date": times[-1]}}}
        return json.dumps(dict(chart=dict(result=[item]))).encode()
    monkeypatch.setattr("openbb_company_research_tool.monitor.feeds.fetch", fake)
    folder = root/day
    panel.capture(folder, CFG, day)
    return folder


def test_end_to_end(tmp_path, monkeypatch):
    root, ledger = tmp_path, tmp_path/"ledger"
    folder = snapshot(root, ORIGIN, monkeypatch, gap=("AAPL",), zero=("KO",))
    first = registration.register(folder, ledger, CFG)
    assert first["primary_equities"] == 7
    assert first["forecasts"]["AAPL"]["reason"] == "INSUFFICIENT_DATA"
    assert "SPY" not in first["forecasts"]
    with pytest.raises(ValueError, match="chronological"):
        registration.register(folder, ledger, CFG, first["head"])
    with pytest.raises(ValueError, match="head"):
        registration.evaluate_ledger(root, ledger, CFG, "0"*64)
    result = registration.evaluate_ledger(root, ledger, CFG, first["head"])
    assert result["pending_origins"] == 1 and not result["scored_equities"]
    second = snapshot(root, first["target"]["to_close"], monkeypatch, gap=("MSFT",), outcome=True)
    last = registration.register(second, ledger, CFG, first["head"])
    result = registration.evaluate_ledger(root, ledger, CFG, last["head"])
    assert result["status"] == "PARTIAL"
    assert result["pending_origins"] == 1 and result["mature_origins"] == 1
    assert result["scored_equities"] == 6
    assert result["models"]["primary6"]["calibration"]["observed_rate"] == 1
    assert result["models"]["primary6"]["scores"]["brier"] == .875**2
    assert result["models"]["shrink18"]["rows"] == 6
    assert result["outcomes"][0]["results"]["NVDA"]["realized_return"] == -.1
    gap = result["outcomes"][0]["results"]["MSFT"]
    assert gap["status"] == "INSUFFICIENT_DATA" and gap["missing_count"] == 1
    (second/"NVDA.chart.json").write_text("{}")
    with pytest.raises(ValueError, match="mismatch"):
        registration.evaluate_ledger(root, ledger, CFG, last["head"])


def test_lag_or_benchmark_never_substituted(tmp_path, monkeypatch):
    equities = tuple(t for t in CFG["companies"] if t != "SPY")
    folder = snapshot(tmp_path, ORIGIN, monkeypatch, gap=equities)
    saved = panel.analyze(folder, CFG)
    assert saved["latest_common_six_block_lag"] == 1
    pin = folder/"forecast.panel.json"
    panel._save(pin, saved)
    receipt = registration.register(folder, tmp_path/"pins", CFG)
    assert receipt["primary_equities"] == 0
    end = snapshot(tmp_path, saved["target"]["to_close"], monkeypatch)
    import hashlib
    scores = panel.score(folder, end, CFG, hashlib.sha256(pin.read_bytes()).hexdigest())
    assert scores["scored_including_benchmark"] == 1
    assert scores["status"] == "INSUFFICIENT_DATA" and not scores["scored_equities"]
    assert scores["evaluation"]["primary6"]["rows"] == 0


def test_missing_maturity_and_backfill(tmp_path, monkeypatch):
    folder = snapshot(tmp_path, ORIGIN, monkeypatch)
    historic = registration.register(folder, tmp_path/"pins", CFG)
    monkeypatch.setattr(panel, "now", lambda: "2025-08-11T21:00:00+00:00")
    with pytest.raises(ValueError, match="outside_capture_window"):
        registration.register(folder, tmp_path/"late", CFG)
    out = registration.evaluate_ledger(tmp_path, tmp_path/"pins", CFG, historic["head"])
    assert out["outcomes"][0]["status"] == "MISSING_MATURITY"
    assert out["status"] == "INSUFFICIENT_DATA"
    record = tmp_path/"pins"/(ORIGIN+".panel.json")
    record.write_bytes(record.read_bytes()+b" ")
    with pytest.raises(ValueError, match="head"):
        registration.evaluate_ledger(tmp_path, tmp_path/"pins", CFG, historic["head"])


def test_strict_outcome_distinguishes_invalid_cash_and_missing_marks(tmp_path, monkeypatch):
    folder = snapshot(tmp_path, ORIGIN, monkeypatch)
    first = registration.register(folder, tmp_path/"pins", CFG)
    end = snapshot(tmp_path, first["target"]["to_close"], monkeypatch, zero=("AAPL",))
    last = registration.register(end, tmp_path/"pins", CFG, first["head"])
    report = registration.evaluate_ledger(tmp_path, tmp_path/"pins", CFG, last["head"])
    outcome = report["outcomes"][0]["results"]
    assert outcome["AAPL"]["reason"] == "zero_dividend_event"
    assert report["scored_equities"] == 8 and report["coverage"] == 8/9
    assert report["models"]["primary6"]["comparisons"]["market"]["rows"] == 8


def test_cli_requires_explicit_universe(tmp_path, monkeypatch, capsys):
    from openbb_company_research_tool.__main__ import main

    monkeypatch.delenv("OPENBB_WATCHLIST", raising=False)
    args = ["probability-register", str(tmp_path), "--ledger", str(tmp_path/"pins")]
    assert main(args) == 2
    assert "OPENBB_WATCHLIST" in json.loads(capsys.readouterr().out)["message"]
    monkeypatch.setenv("OPENBB_WATCHLIST",
                       str(Path(__file__).resolve().parents[2]/"examples/probability-watchlist.json"))
    folder = snapshot(tmp_path, ORIGIN, monkeypatch)
    args[1] = str(folder)
    assert main(args) == 0
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["configured_equities"] == receipt["primary_equities"] == 9
    assert main(["probability-evaluate", str(tmp_path), "--ledger", args[-1],
                 "--head", receipt["head"]]) == 2
    assert json.loads(capsys.readouterr().out)["pending_origins"] == 1


def test_failed_publication_and_incompatible_calendar(tmp_path, monkeypatch):
    import os
    ledger = tmp_path/"ledger"
    first = snapshot(tmp_path, ORIGIN, monkeypatch)
    with monkeypatch.context() as ctx:
        def interrupt(*args):
            raise OSError("incomplete write")
        ctx.setattr(os, "fsync", interrupt)
        with pytest.raises(OSError, match="incomplete write"):
            registration.register(first, ledger, CFG)
        assert not list(ledger.glob("*.panel.json"))
    tip = registration.register(first, ledger, CFG)
    second = snapshot(tmp_path, tip["target"]["to_close"], monkeypatch)
    monkeypatch.setattr(panel.xc, "__version__", "different")
    with pytest.raises(ValueError, match="incompatible"):
        registration.register(second, ledger, CFG, tip["head"])
    assert len(list(ledger.glob("*.panel.json"))) == 1
