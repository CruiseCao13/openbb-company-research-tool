"""One real issuer cash-flow diagnostic; missing market prerequisites veto a decision.

Not the frozen panel replay or a historically unobserved holdout. No network I/O.
"""
import hashlib
import json
from pathlib import Path
import sys

import duckdb
import numpy as np
import pandas as pd

from research.valuation.model import _forecast

ROOT = Path(__file__).resolve().parents[2]
POLICY = {
    "id": "WHR-rebuild-diagnostic-v1",
    "normalized_sha256": "fac0427fe3e0ff08e33564a88830523678dcb8f5f2bdfbb2196fe94f910f5f6b", "issuer_cik": "0000106640",
    "history_years": [2019, 2020], "origin": "2021-01-28",
    "target_year": 2022, "forecast_years": 2,
    "model": "unchanged research.valuation.model._forecast",
    "baseline": "2020 CFO minus capex held flat",
    "metric": "absolute USD error of CFO minus capex",
    "scope": "one inspected retrospective issuer; not a holdout or investment test",
}


def run(capture, output):
    capture, output = map(lambda p: Path(p).resolve(), (capture, output))
    if any(p.is_relative_to(ROOT) for p in (capture, output)) or output.exists():
        raise ValueError("fresh private output outside checkout required")
    if output.is_relative_to(capture) or capture.is_relative_to(output):
        raise ValueError("inputs and outputs must not overlap")
    source = capture / "normalized.json"
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != POLICY["normalized_sha256"]:
        raise ValueError("normalized release mismatch; review and freeze a new protocol")
    data = json.loads(raw)
    for name, pin in data["source_sha256"].items():
        if Path(name).name != name:
            raise ValueError("source name must be local")
        if hashlib.sha256((capture / name).read_bytes()).hexdigest() != pin:
            raise ValueError("capture changed")
    history = pd.DataFrame(data["prior"]).sort_values("fiscal_year")
    if history.fiscal_year.tolist() != POLICY["history_years"] or not history.cik.eq(POLICY["issuer_cik"]).all():
        raise ValueError("wrong issuer or history")
    if not history.disclosed_on.lt(POLICY["origin"]).all():
        raise ValueError("future information in history")
    fields = ["revenue", "operating_income", "cfo", "capex"]
    if not np.isfinite(history[fields]).all().all() or (history.capex < 0).any():
        raise ValueError("incomplete or invalid drivers")
    estimate = {"revenue": float(history.revenue.iloc[-1]), "forecast_years": POLICY["forecast_years"]}
    status = _forecast(estimate, history)
    if status != "forecast":
        raise ValueError("production forecast rejected: " + status)
    # Outcomes become visible only after the production estimate is fixed.
    target = data["outcome"]
    if (target["fiscal_year"] != POLICY["target_year"] or target["cik"] != POLICY["issuer_cik"]
            or target["disclosed_on"] <= "2022-12-31"):
        raise ValueError("wrong outcome or disclosure clock")
    actual = target["cfo"] - target["capex"]
    flat = float(history.cfo.iloc[-1] - history.capex.iloc[-1])
    predicted = float(estimate["cash_forecast"])
    blockers = ["no_certified_dated_security_link", "no_usable_price_history",
                "corporate_actions_and_terminal_returns_unverified", "no_original_SEC_acceptance_capture",
                "no_joint_market_or_portfolio_history", "no_calibrated_return_distribution",
                "single_inspected_issuer_not_independent_validation"]
    result = dict(policy=POLICY, status="BLOCKED", action="NO_ACTION", execution_allowed=False,
                  scientific_status="NOT_VALIDATED", observation_count=1,
                  source_sha256=data["source_sha256"], normalized_sha256=hashlib.sha256(raw).hexdigest(),
                  forecast=estimate, actual_cash_proxy_usd=actual, flat_cash_proxy_usd=flat,
                  model_absolute_error_usd=float(np.abs(predicted - actual)),
                  flat_absolute_error_usd=float(np.abs(flat - actual)),
                  blockers=blockers, stages={
                      "fundamentals": "OBSERVED_ISSUER_RELEASE_UNVERIFIED_PIT",
                      "cash_forecast": "COMPUTED_EXISTING_MODEL", "valuation": "BLOCKED",
                      "statistical_inference": "BLOCKED_N_EQUALS_ONE", "return_distribution": "BLOCKED",
                      "risk_veto": "NO_ACTION", "outcome": "OBSERVED_CASH_ONLY_NOT_INVESTMENT_RETURN"},
                  alternatives={k: {"status": "BLOCKED", "reason": "missing_joint_market_and_risk_inputs"}
                                for k in ("buy", "hold", "reduce", "sell", "wait", "market")})
    output.mkdir(parents=True)
    history.to_parquet(output / "drivers.parquet", index=False)
    pd.DataFrame([target]).to_parquet(output / "cash_outcome.parquet", index=False)
    with duckdb.connect(str(output / "rebuild.duckdb")) as db:
        db.execute("SET threads=2; SET memory_limit='512MB'")
        db.read_parquet(str(output / "drivers.parquet")).create("drivers")
        db.read_parquet(str(output / "cash_outcome.parquet")).create("cash_outcome")
    (output / "record.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    return result


if __name__ == "__main__":
    print(json.dumps(run(*sys.argv[1:]), indent=2, allow_nan=False))
