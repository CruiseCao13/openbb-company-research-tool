"""Hand-calculable fixtures only."""
from pathlib import Path
import json
import pytest

pytest.importorskip("financetoolkit")
from openbb_company_research_tool.monitor.dual import market, capital, discount, statements, binary_check


def test_grouped_comparison_and_degenerate_samples():
    r = json.loads(Path("examples/verify-returns.json").read_text())
    checks = market(r, r)["checks"]
    for k in ("total_return", "annualized_return", "max_drawdown", "volatility", "sharpe",
              "beta", "covariance", "correlation", "risk_contribution", "alpha"):
        assert checks[k]["status"] == "MATCH", k
    assert checks["var"]["status"] == checks["expected_shortfall"]["status"] == "DEFINITION_MISMATCH"
    assert checks["beta"]["value"] == pytest.approx(1.)
    assert checks["risk_contribution"]["value"] == pytest.approx(.5*checks["volatility"]["value"])
    assert checks["total_return"]["value"] == pytest.approx(.02)
    assert checks["max_drawdown"]["value"] == pytest.approx(-.1)
    assert checks["sortino"]["status"] == "UNDEFINED"
    with pytest.raises(ValueError):
        market(r, r | {"annual_rf": .03})


def test_hand_capital_and_definition():
    check = capital(100., 10., 5., 100., .04, 1.2, .1, 25., 100.)
    assert check["value"] == pytest.approx((112+3.75)/1100)
    assert check["status"] == "MATCH"
    pv = discount(100., .1, .1, 0., 1)
    assert pv["value"] == pytest.approx(1100.)
    assert pv["toolkit"] == pytest.approx(100/1.1 + 1210/1.21)
    assert pv["status"] == "DEFINITION_MISMATCH"
    assert statements(dict(income=20, avg_assets=100))["roa"]["value"] == .2


def test_frozen_kelly_needs_sources():
    with pytest.raises(ValueError):
        binary_check(.65, "", "", .05, .01)
    r = binary_check(.65, "external fixture", "frozen binary test", .05, .01)
    assert r["status"] == "MATCH" and r["constraints_satisfied"]
    assert r["binary_fraction"] == pytest.approx(.3)
