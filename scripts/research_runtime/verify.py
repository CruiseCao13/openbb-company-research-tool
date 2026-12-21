"""Exchange plain private tables with base R. Independent arithmetic, common inputs."""
import json
from pathlib import Path
import subprocess
import sys

import pandas as pd

from research.core.finance import tail_loss
from score import read_seals


def verify(root, out):
    for src, name, fields in (
        ("fundamentals/drivers", "drivers", "cik accession fiscal_start fiscal_end available_from censor_from "
         "revenue operating_income cfo capex revenue_status operating_income_status cfo_status capex_status"),
        ("cash/errors", "errors", "cik accession day cash_proxy cash_forecast status target_accession "
         "observed_cash model_scaled_abs flat_scaled_abs"),
        ("score/paths", "paths", "cik origin day stock market cash"),
        ("study/probabilities", "pred", "day loss base illiquidity gap activity manager_change")
    ):
        pd.read_parquet(root / (src + ".parquet"), columns=fields.split()).to_csv(
            out / (name + ".csv"), index=False, date_format="%Y-%m-%d")
    tables, risk = [], []
    for i, item in enumerate(read_seals(root)):
        case = item["case"]
        tables.append(item["estimate"])
        for key, daily in case["daily_returns"].items():
            risk.extend(dict(group=f"{i}-{key}", ret=r, var=tail_loss(daily)[0],
                             es=item["record"]["current_review"]["daily_asset_es"][key])
                        for r in daily)
    pd.DataFrame(tables).to_csv(out / "valuation.csv", index=False)
    pd.DataFrame(risk).to_csv(out / "history.csv", index=False)
    binary = Path(sys.executable).with_name("Rscript")
    report = subprocess.check_output([binary if binary.exists() else "Rscript", "--vanilla",
                                      Path(__file__).with_name("check.R"), out, root / "score/actions.csv"],
                                     timeout=240, text=True)
    print(report)
    checks = dict(line.split("=", 1) for line in report.splitlines() if "=" in line)
    cash = json.loads((root / "cash/result.json").read_text())
    study = json.loads((root / "study/result.json").read_text())
    expected = {"cash_gain": cash["mean_scaled_gain"], "issuer_gain": cash["equal_issuer_gain"],
                "base": study["base_brier"], **{k: x["brier"] for k, x in study["additions"].items()}}
    if checks.get("status") != "VERIFIED" or not all(
            abs(float(checks[k]) - v) < 1e-10 for k, v in expected.items()):
        raise ArithmeticError("R summary does not reconcile")
    return checks
