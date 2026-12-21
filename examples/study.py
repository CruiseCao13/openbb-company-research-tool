"""Compute aggregate exhibits from a completed local replay and base R."""
from contextlib import closing
import json
import math
from pathlib import Path
import platform
import subprocess

import numpy as np
import pandas as pd
from scipy.stats import ttest_rel

from openbb_company_research_tool import __version__
from openbb_company_research_tool.monitor import analytics, store, worker
from research.core.finance import total_wealth
from research.core.math import drawdown_path, log_returns, period_returns, rolling_return, sample_volatility
from research.verification import VERSION
from validation.return_reference import r_reference

HERE = Path(__file__).resolve().parent
BINS = [-20, -5, -3, -2, -1, 0, 1, 2, 3, 5, 20]


def calculate(db, ticker, cfg, rate):
    snap = store.rows(db, "research_snapshots", ticker)[0]["payload"]
    _, request = analytics.quote_window(db, ticker, cfg, rate)
    frame = pd.DataFrame(request["observations"]).set_index("date")
    if (frame.index[0], frame.index[-1]) != ("2024-12-31", cfg["as_of"]):
        raise ValueError("unexpected endpoints")
    wealth = total_wealth(frame, basis=request["basis"])
    daily = period_returns(wealth, expected_index=frame.index)
    drawdown = drawdown_path(wealth)
    checks = snap["risk"]["checks"]
    if not math.isclose(wealth.iloc[-1]-1, checks["total_return"]["value"], abs_tol=1e-13):
        raise ValueError("stale snapshot")
    r = r_reference(request)
    if len(r) != 8:
        raise ValueError("incomplete R comparison")
    for metric, value in r.items():
        row = checks[metric]
        ok = math.isclose(row["value"], value, abs_tol=row["atol"], rel_tol=row["rtol"])
        row.update(r=value, r_delta=row["value"]-value, r_status="MATCH" if ok else "MISMATCH")

    # Preserve only month-end summaries plus the exact daily trough for the exhibit.
    dates = pd.to_datetime(frame.index)
    ends = np.flatnonzero(~dates.to_period("M").duplicated(keep="last"))
    points = []
    for i in sorted(set(ends) | {int(drawdown.argmin())}):
        points.append(dict(date=frame.index[i], price=round(100*frame.close.iloc[i]/frame.close.iloc[0], 3),
                           wealth=round(100*wealth.iloc[i], 3), drawdown=round(100*drawdown.iloc[i], 3)))
    windows = [dict(date=frame.index[i], total=rolling_return(wealth.iloc[:i+1], 21),
                    vol=sample_volatility(daily.iloc[i-21:i], cfg["periods"])) for i in range(21, len(frame))]
    counts = np.histogram(daily*100, bins=BINS)[0]
    if sum(counts) != len(daily):
        raise ValueError("histogram overflow")
    output = dict(checks=checks, input_digest=snap["risk"]["input_digest"],
                  price_return=rolling_return(frame.close, len(daily)),
                  sum_log=float(log_returns(wealth, expected_index=frame.index).sum()),
                  points=points, counts=counts.tolist(), dividends=int(frame.dividend.gt(0).sum()),
                  trough=drawdown.idxmin(), last_21=windows[-1],
                  peak_vol=max(windows, key=lambda item: item["vol"]), missing=snap["missing"])
    if ticker == "AAPL":
        annual = analytics.fiscal(db, ticker)[0][:5]
        fields = "revenue income cfo capex fcf cash debt".split()
        history = []
        for row in reversed(annual):
            inputs = analytics.cash_fields(row["fields"])
            history.append(dict(period=row["period"], filed=row["filed"], accession=row["accession"],
                                **{key: inputs[key]/1e9 for key in fields}))
        output.update(statements_usd_bn=history, share_record=snap["share_record"],
                      multiples={k: snap["metrics"][k]["value"] for k in
                                 ("pe", "pb", "ps", "ev_ebitda", "net_margin", "operating_margin")},
                      grid=snap["valuation"]["equity_grid"],
                      capital={k: snap["field_inputs"][k] for k in
                               ("market_cap", "enterprise_value", "borrow", "repay", "eps")})
    return output, daily


def study(db):
    cfg = json.loads((HERE / "window.json").read_text())
    rate = store.rows(db, "macro_data", "US3M")[0]["payload"]["value"]
    apple, x = calculate(db, "AAPL", cfg, rate)
    spy, y = calculate(db, "SPY", cfg, rate)
    if not x.index.equals(y.index):
        raise ValueError("unaligned dates")
    result = ttest_rel(x, y)
    interval = result.confidence_interval(.95)
    return dict(start="2024-12-31", end=cfg["as_of"], returns=len(x), annualization=cfg["periods"],
                rate=rate, confidence=cfg["confidence"], target=0, bins_pct=BINS,
                toolkit=analytics.dual.TOOLKIT, version=__version__, formula=VERSION,
                python=platform.python_version(), r=subprocess.check_output(
                    ["Rscript","--vanilla","-e","cat(as.character(getRversion()))"], text=True).strip(),
                AAPL=apple, SPY=spy, portfolio_vol=sample_volatility((x+y)/2, cfg["periods"]),
                paired_daily=dict(mean=float((x-y).mean()), p=result.pvalue, ci95=list(interval)))


if __name__ == "__main__":
    with closing(store.connect(worker.paths()[1], True)) as db:
        data = study(db)
    (HERE / "study.json").write_text(json.dumps(data, indent=2, allow_nan=False)+"\n")
    print(json.dumps({"period": [data["start"], data["end"]], "n": data["returns"],
                      "rates": data["AAPL"]["grid"]["assumptions"]}))
    if any(c.get("r_status") == "MISMATCH" or c["status"] == "MISMATCH"
           for t in ("AAPL", "SPY") for c in data[t]["checks"].values()):
        raise SystemExit("numerical mismatch, see study.json")
