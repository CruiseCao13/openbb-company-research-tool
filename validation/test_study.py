"""Offline checks of study boundaries, numerical identities and every publication file."""
import json
import math
from pathlib import Path
from xml.etree import ElementTree

import pandas as pd
import pytest

from openbb_company_research_tool import log_returns
from openbb_company_research_tool.monitor import analytics, capture, store, worker
from openbb_company_research_tool.presentation import render

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "examples/study.json"


def test_grid_and_reverse_solution():
    d = json.loads(INPUT.read_text())["AAPL"]
    cfg = json.loads((ROOT/"examples/window.json").read_text())["equity_scenarios"]["AAPL"]
    observed = d["statements_usd_bn"][-1]
    cash = (observed["cfo"]-observed["capex"])*1e9+d["capital"]["borrow"]-d["capital"]["repay"]
    x = dict(fcfe_proxy=cash, shares=d["share_record"]["shares"], market_cap=d["capital"]["market_cap"])
    grid = analytics.equity_grid(x, cfg)
    assert analytics.equity_grid(x | {"fcfe_proxy":-1},cfg)["status"] == "INSUFFICIENT_DATA"
    for k, row, g, expected in zip(cfg["equity_costs"], grid["usd_per_share"],
                                   grid["implied_growth"], d["grid"]["usd_per_share"]):
        assert row == pytest.approx(expected, abs=1e-8, rel=1e-12)
        def equity(growth):
            flows = [cash*((1+growth)/(1+k))**i for i in range(1,6)]
            return sum(flows)+flows[-1]*1.02/(k-.02)
        assert equity(g) == pytest.approx(x["market_cap"], rel=1e-10)
        for growth, v in zip(cfg["growth"], row):
            assert equity(growth)/x["shares"] == pytest.approx(v, rel=1e-12)


def test_log_and_compound():
    prices = pd.Series([100.,110.,99.])
    assert log_returns(prices,expected_index=prices.index).sum() == pytest.approx(math.log(.99))
    with pytest.raises(ValueError):
        log_returns(prices,expected_index=pd.Index([0,1,3]))


def test_snapshot_identities_and_comparisons():
    d = json.loads(INPUT.read_text())
    assert set(json.loads((ROOT/"examples/sources.json").read_text())) == set(capture.FILES)
    for ticker in ("AAPL","SPY"):
        s = d[ticker]
        assert sum(s["counts"]) == d["returns"] == 250
        assert len(s["points"]) == 14 and s["dividends"] == 4
        checks = s["checks"]
        assert math.expm1(s["sum_log"]) == pytest.approx(checks["total_return"]["value"], abs=1e-12)
        assert math.expm1(s["sum_log"]*252/250) == pytest.approx(checks["annualized_return"]["value"], abs=1e-12)
        assert min(r["drawdown"] for r in s["points"])/100 == pytest.approx(
            checks["max_drawdown"]["value"], abs=5.01e-6)
        assert [c["r_status"] for c in checks.values() if "r" in c] == ["MATCH"]*8
        for key, c in checks.items():
            assert c["status"] == ("DEFINITION_MISMATCH" if key in {
                "sortino","var","expected_shortfall"} else "MATCH")
            for field in ("r","toolkit"):
                if field in c and (field=="r" or c["status"]=="MATCH"):
                    assert math.isclose(c["value"],c[field],rel_tol=c["rtol"],abs_tol=c["atol"])
    assert "grid" not in d["SPY"]


def test_no_refresh_of_replay(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENBB_MONITOR_HOME", str(tmp_path))
    db = store.connect(tmp_path/"watch.db")
    with db:
        db.execute("INSERT INTO schedules VALUES ('study',NULL,0,'fixture',NULL)")
    db.close()
    monkeypatch.setattr(worker.shutil, "disk_usage", lambda root: type("Usage",(),{"free":10**11}))
    with pytest.raises(ValueError, match="isolated"):
        worker.run(offline=True)


def test_published_figures_and_report(tmp_path):
    for command, dest, size in (("charts","docs/figures",7),("report","docs",1)):
        files = render(command,INPUT,tmp_path)["files"]
        assert len(files) == size
        for f in files:
            assert (tmp_path/f).read_bytes() == (ROOT/dest/f).read_bytes()
            if f.endswith(".svg"):
                element = ElementTree.parse(tmp_path/f).getroot()
                assert element.tag.endswith("svg")
                assert not any(e.tag.endswith("script") for e in element.iter())
