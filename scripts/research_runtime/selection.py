"""Retrospective selection contrast. Only controls get new outcome labels."""
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd
import statsmodels.api as sm

from origins import quotes
from panel import connect, session_index
from score import read_seals

CONTROLS = {"unpriced_or_forecast_unavailable", "no_bounded_path"}


def groups(root):
    sealed = read_seals(root)
    labels = {(i["case"]["issue"], i["case"]["observed_on"]): "selected" for i in sealed}
    for y in range(2015,2020):
        for x in json.loads((root / f"lock{y}/exclusions.json").read_text()):
            key = (x["issue"], x["day"])
            if key in labels:
                raise ValueError("ambiguous formation group")
            labels[key] = "control" if x["reason"] in CONTROLS else "excluded"
    data = pd.read_parquet(root/"candidates/candidates.parquet")
    keys = list(zip(data.security_id, data.day.dt.strftime("%Y-%m-%d")))
    if len(keys)!=len(labels) or set(keys)!=set(labels):
        raise ValueError("formation receipts do not partition candidates")
    data["arm"] = [labels[k] for k in keys]
    return data[data.arm!="excluded"]


def contrast(data):
    x = data.groupby(["day","arm"]).stock.mean().unstack().dropna()
    if len(x)<3:
        raise ValueError("insufficient common dates")
    d = x.selected - x.control
    fit = sm.OLS(d.to_numpy(), np.ones(len(d))).fit(
        cov_type="HAC", cov_kwds={"maxlags":1,"use_correction":True}, use_t=True)
    loo = (d.sum()-d)/(len(d)-1)
    return dict(common_dates=len(d), selected_minus_control=d.mean(), hac95=fit.conf_int()[0].tolist(),
                omit_date_range=[loo.min(),loo.max()])


def evaluate(root, out):
    origins = groups(root)
    cal = session_index()
    ff = pd.read_parquet(root/"market/factors.parquet").set_index("date")
    scored = pd.read_parquet(root/"score/scored.parquet").set_index(["cik","day"])
    absent = {(r["cik"],r["day"]):r["reason"]
              for r in json.loads((root/"score/missing.json").read_text())}
    output, raw = [], []
    with connect() as db:
        db.read_parquet(str(root/"market/bars.parquet")).create_view("bars")
        for ticker, group in origins.groupby("ticker"):
            bars = db.execute("select * from bars where ticker=? order by day",[ticker]).df().set_index("day")
            for r in group.itertuples():
                i = cal.get_loc(r.day)
                dates = cal[i+1:i+23]
                day = str(r.day.date())
                row = dict(cik=r.cik, day=day, arm=r.arm)
                key = r.cik,day
                if r.arm=="selected":
                    reason = absent.get(key)
                    if reason is None:
                        stock, market = scored.loc[key, ["stock","market"]]
                else:
                    x, reason = quotes(bars, dates)
                    if reason is None:
                        stock = x.wealth.iloc[-1]-1
                        f = ff.loc[dates[1:]]
                        market = (1+f.RF+f["Mkt-RF"]).prod()-1
                if reason:
                    output.append(dict(**row, status=reason))
                    continue
                if not np.isfinite([stock,market]).all() or len(dates)!=22:
                    raise ValueError("invalid target")
                output.append(dict(**row, status="observed", stock=stock, market=market, excess=stock-market))
                sample = bars.loc[dates,["close","dividend"]]
                raw.append(sample.reset_index().assign(origin=day, cik=r.cik, arm=r.arm, target=stock))
    panel = pd.DataFrame(output)
    panel.to_parquet(out/"coverage.parquet",index=False)
    pd.concat(raw).to_csv(out/"prices.csv", index=False)
    complete = panel[panel.status=="observed"]
    if len(complete[complete.arm=="selected"]) != len(scored):
        raise ValueError("selected sample changed")
    result = contrast(complete)
    for k,g in panel.groupby("arm"):
        h = g[g.status=="observed"]
        result[k] = dict(origins=len(g),observed=len(h), issuers=h.cik.nunique(),
            dates=h.day.nunique(),coverage=g.status.value_counts().to_dict(),
            average_stock=h.stock.mean(), equal_date_excess=h.groupby("day").excess.mean().mean(),
            loss_rate=(h.stock<0).mean())
    binary = Path(sys.executable).with_name("Rscript")
    check = subprocess.check_output([binary if binary.exists() else "Rscript", "--vanilla",
        Path(__file__).with_name("selection.R"),out/"prices.csv"],text=True,timeout=180)
    n, estimate = check.split()
    if int(n)!=len(complete) or not abs(float(estimate)-result["selected_minus_control"])<1e-10:
        raise ValueError("R contrast mismatch")
    return dict(**result, r_checked_paths=int(n), action="NO_ACTION", strict_admissions=0)
