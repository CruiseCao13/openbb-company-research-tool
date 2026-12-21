"""Synthetic formula fixtures, transport behavior and independent references."""
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from openbb_company_research_tool import list_capabilities, verify_returns
from validation.return_reference import r_reference

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def request_data():
    return json.loads((ROOT / "examples/verify-returns.json").read_text())


def test_claims_are_not_a_calculation_status(request_data):
    r = verify_returns(request_data)
    assert (r["status"], r["data_quality"]) == ("SUCCESS", "LIMITED")
    assert r["metrics"]["total_return"]["value"] == pytest.approx(.02)
    assert r["metrics"]["max_drawdown"]["value"] == pytest.approx(-.10)
    assert r["comparisons"]["total_return"]["status"] == "MATCH"
    assert r["comparisons"]["max_drawdown"]["status"] == "MISMATCH"
    assert r["comparisons"]["max_drawdown"]["difference"] == pytest.approx(-.05)
    assert r["comparisons"]["sharpe"]["status"] == "DEFINITION_MISMATCH"
    assert r["comparisons"]["expected_shortfall"]["status"] == "MATCH"
    assert set(r["metrics"]) == set(list_capabilities()["metrics"])
    without = verify_returns(request_data | {"claims": {}})
    assert r["input_digest"] == without["input_digest"]
    assert r["metrics"] == without["metrics"]


def test_unknown_incomplete_and_malformed_claims(request_data):
    request_data["claims"].update(unknown={}, sortino={"value": 1}, var={"value": True})
    request_data["claims"]["total_return"]["unit"] = "percent"
    request_data["claims"]["expected_shortfall"]["parameters"]["confidence"] = .99
    r = verify_returns(request_data)["comparisons"]
    assert r["unknown"]["status"] == "UNSUPPORTED"
    assert r["sortino"]["status"] == "INSUFFICIENT_DATA"
    assert r["var"]["status"] == "INVALID_INPUT"
    assert r["total_return"]["fields"] == ["unit"]
    assert r["expected_shortfall"]["fields"] == ["parameters"]


@pytest.mark.parametrize("key,value", [("annual_rf", -1), ("annual_target", True),
                                        ("frequency", "annual"), ("periods_per_year", 0),
                                        ("confidence", 1), ("basis", "adjusted_close"),
                                        ("as_of", "2024-01-05"), ("formula", "override")])
def test_bad_parameters_cannot_mutate_definitions(request_data, key, value):
    assert verify_returns(request_data | {key: value})["status"] == "INVALID_INPUT"


def test_no_gap_fill_or_extra_session(request_data):
    obs = request_data["observations"]
    saved = obs.pop(2)
    r = verify_returns(request_data)
    assert r["data_quality"] == "MISSING" and "metrics" not in r
    obs.insert(2, saved)
    saved["date"] = "2024-01-07"
    assert verify_returns(request_data)["status"] == "INVALID_INPUT"
    saved["date"] = obs[1]["date"]
    assert verify_returns(request_data)["status"] == "INVALID_INPUT"


def test_calendar_holiday_and_missing_exchange_session(request_data):
    pytest.importorskip("exchange_calendars")
    request_data.pop("expected_sessions")
    request_data["calendar"] = "XNYS"
    assert verify_returns(request_data)["status"] == "SUCCESS"
    del request_data["observations"][2]
    assert verify_returns(request_data)["status"] == "INSUFFICIENT_DATA"


@pytest.mark.parametrize("k,x", [("close", True), ("close", 0), ("split_ratio", 0),
                                  ("dividend", -1), ("close", float("inf")), ("close", "99")])
def test_numeric_fields_are_strict(request_data, k, x):
    request_data["observations"][2][k] = x
    assert verify_returns(request_data)["status"] == "INVALID_INPUT"


def test_adjusted_basis_does_not_apply_split_twice(request_data):
    initial = verify_returns(request_data)
    request_data["basis"] = "split_adjusted"
    assert verify_returns(request_data)["status"] == "INVALID_INPUT"
    request_data["observations"][0]["close"] = 50
    request_data["observations"][1]["split_ratio"] = 1
    r = verify_returns(request_data)
    for k, row in initial["metrics"].items():
        assert r["metrics"][k]["value"] == pytest.approx(row["value"])
    assert r["input_digest"] != initial["input_digest"]


def test_partial_and_undefined_are_serializable(request_data):
    for row in request_data["observations"]:
        row.update(close=1., dividend=0., split_ratio=1.)
    r = verify_returns(request_data)
    assert r["status"] == "PARTIAL"
    assert r["metrics"]["sharpe"]["status"] == "UNDEFINED"
    assert r["metrics"]["volatility"]["value"] == 0.
    assert r["metrics"]["total_return"]["value"] == 0.
    json.dumps(r, allow_nan=False)
    request_data["observations"] = request_data["observations"][:2]
    request_data["expected_sessions"] = request_data["expected_sessions"][:2]
    r = verify_returns(request_data)
    assert r["metrics"]["volatility"]["status"] == "INSUFFICIENT_DATA"


@pytest.mark.parametrize("bad", ['{"x": 1, "x": 2}', '{"annual_rf": NaN}', '[]'])
def test_cli_machine_failures(bad):
    cmd = [sys.executable, "-m", "openbb_company_research_tool", "verify"]
    result = subprocess.run(cmd, input=bad, cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 2 and not result.stderr
    assert json.loads(result.stdout)["status"] == "INVALID_INPUT"


def test_nonfinite_claim_does_not_break_cli_or_other_metrics(request_data):
    request_data["claims"]["sharpe"]["parameters"]["annual_rf"] = "huge"
    bad = json.dumps(request_data).replace('"huge"', '1e9999')
    output = subprocess.run([sys.executable, "-m", "openbb_company_research_tool", "verify"], cwd=ROOT,
                            input=bad, capture_output=True, text=True, check=True)
    result = json.loads(output.stdout)
    assert result["comparisons"]["sharpe"]["status"] == "INVALID_INPUT"
    assert result["comparisons"]["total_return"]["status"] == "MATCH"


def test_cli_python_parity(request_data):
    cmd = [sys.executable, "-m", "openbb_company_research_tool", "verify"]
    out = subprocess.run(cmd, cwd=ROOT, input=json.dumps(request_data),
                         text=True, capture_output=True, check=True)
    assert json.loads(out.stdout) == verify_returns(request_data)


@pytest.mark.skipif(not shutil.which("Rscript"), reason="base R unavailable")
def test_independent_r_recalculation(request_data):
    reference = r_reference(request_data)
    actual = verify_returns(request_data)["metrics"]
    assert set(reference) == set(actual)
    definitions = list_capabilities()["metrics"]
    for key, value in reference.items():
        spec = definitions[key]
        assert math.isclose(actual[key]["value"], value, abs_tol=spec["absolute_tolerance"],
                            rel_tol=spec["relative_tolerance"]), key


def test_claim_digest_and_schema_do_not_allow_stale_input_match(request_data):
    from openbb_company_research_tool import request_schema
    r = verify_returns(request_data)
    assert request_schema()["title"] == r["schema"]
    request_data["schema"] = r["schema"]
    request_data["claims"]["total_return"]["input_digest"] = r["input_digest"]
    assert verify_returns(request_data)["comparisons"]["total_return"]["status"] == "MATCH"
    request_data["observations"][2]["close"] += 1
    mismatch = verify_returns(request_data)["comparisons"]["total_return"]
    assert mismatch["fields"] == ["input_digest"]
    assert verify_returns(request_data | {"schema": "other"})["status"] == "INVALID_INPUT"


def test_cash_and_reverse_split_share_the_ex_date(request_data):
    # Buy four shares at 100. After consolidation into one share worth 380,
    # reinvest 10 in cash at that close. Wealth is 390 against 400 at entry.
    request_data["observations"] = request_data["observations"][:2]
    request_data["expected_sessions"] = request_data["expected_sessions"][:2]
    request_data["observations"][1].update(close=380, dividend=10, split_ratio=.25)
    result = verify_returns(request_data)
    actions = result["diagnostics"]["actions"]
    assert actions["event_coverage"] == "caller_declared"
    assert actions["split_treatment"] == "explicit"
    event, = actions["events"]
    assert event["price_return"] == pytest.approx(-.05)
    assert event["cash_return"] == pytest.approx(.025)
    assert event["interval_return"] == pytest.approx(390/400 - 1)
    assert event["interval_return"] == pytest.approx(result["metrics"]["total_return"]["value"])


def test_no_double_counted_action_in_split_adjusted_ledger(request_data):
    request_data["observations"][0]["close"] = 50
    request_data["observations"][1]["split_ratio"] = 1
    request_data["basis"] = "split_adjusted"
    actions = verify_returns(request_data)["diagnostics"]["actions"]
    assert actions["split_treatment"] == "included_in_prices"
    event, = actions["events"]
    assert event["date"] == "2024-01-08"
    assert event["cash_return"] == pytest.approx(1 / 49.5)
    assert event["interval_return"] == pytest.approx(event["cash_return"] + event["price_return"])
