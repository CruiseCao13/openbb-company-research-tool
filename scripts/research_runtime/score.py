"""Resolve the held interval only after checking all five formation seals."""
import json
from pathlib import Path
from collections import Counter

import numpy as np
import pandas as pd

from panel import connect, FILES, session_index
from origins import quotes
from research.decision.historical import _outcomes, _policy
from research.decision.review import ACTIONS, Case
from research.panel.checks import digest

LOCK = FILES.parents[2]/"docs/runtime/origin-lock.json"


def read_seals(root):
    lock = json.loads(LOCK.read_text())
    if lock["source_sha256"]!=digest(FILES):
        raise ValueError("different source release")
    items = []
    for year, pin in lock["years"].items():
        folder = root/("lock"+year)
        if digest(folder/"result.json") != pin["sha256"]:
            raise ValueError("origin manifest mismatch")
        manifest = json.loads((folder/"result.json").read_text())["manifest"]
        if len(manifest)!=pin["origins"]:
            raise ValueError("missing origin")
        for row in manifest:
            path = folder/row["file"]
            if digest(path)!=row["sha256"]:
                raise ValueError("origin changed")
            items.append(json.loads(path.read_text()))
    return items


def score(root, out):
    items = read_seals(root)
    p = _policy()
    idx = session_index()
    ff = pd.read_parquet(root/"market/factors.parquet").set_index("date")
    events = pd.read_parquet(root/"archive/filings.parquet",filters=[("form","=","8-K")],
                             columns=["cik","accepted"])
    event_days = {k:set(x.accepted.dt.normalize().dropna()) for k,x in events.groupby("cik")}
    rows, actions, missing, paths = [], [], [], []
    with connect() as db:
        db.read_parquet(str(root/"market/bars.parquet")).create_view("bars")
        for item in items:
            case = Case.model_validate(item["case"])
            record = item["record"]
            est = item["estimate"]
            day = pd.Timestamp(case.observed_on)
            i = idx.get_loc(day)
            dates = idx[i+1:i+23]
            if (len(dates)!=22 or str(dates[0].date())!=case.as_of or
                    str(dates[-1].date())!=case.horizon_end):
                raise ValueError("misaligned exchange clock")
            data = db.execute("""select * from bars where ticker=? and day between ? and ?
                              order by day""",[item["ticker"],dates[0],dates[-1]]).df().set_index("day")
            x, reason = quotes(data, dates)
            key = dict(cik=case.cik,day=case.observed_on,end=case.horizon_end)
            if reason:
                missing.append(dict(**key,reason=reason))
                continue
            x["stock"] = x.stock_return
            x["market"] = ff.RF+ff["Mkt-RF"]
            x["cash"] = ff.RF
            x["verified_day"] = False
            x["gap"] = x.open/x.close.shift()-1
            path = x.iloc[1:].rename_axis("day").reset_index()
            if len(path)!=21 or not np.isfinite(path[["stock","market","cash"]]).all().all():
                raise ValueError("incomplete outcomes")
            actual = _outcomes(case,record,path,p)
            stock = actual["asset_returns"][case.issue]
            market = actual["asset_returns"][case.benchmark]
            probability = sum(s.probability for s in case.scenarios if s.returns[case.issue]<0)
            first = record["alternatives"]["hold"]
            hold = actual["outcomes"]["hold"]
            hits = hold["stock_budget_miss_days"]
            near = any(any(pd.Timestamp(d)+pd.Timedelta(days=k) in event_days.get(case.cik,set())
                           for k in [-1,0,1]) for d in hits)
            rows.append(dict(**key,**item["predictors"],stock=stock,market=market,loss=int(stock<0),
                             frequency=probability,brier=(probability-int(stock<0))**2,
                             hold_within=first["budget_counts"]["hard_breaches"]==0,
                             missed=bool(hits), near_8k=near,min_gap=path.gap.min(),
                             cash_proxy=est["cash_proxy"],price=case.price,
                             valuation=est["status"],equity_cost=est["equity_cost"]))
            for name in ACTIONS:
                r, a = record["alternatives"][name],actual["outcomes"][name]
                if not r["execution_blockers"]:
                    raise ValueError("unexpected execution authority")
                actions.append(dict(**key,action=name,net=a["net"],expected=r["expected_return"],
                            utility=r["expected_log_utility"],shortfall=a["market_shortfall"],
                            cost=r["funding"]["assumed_cost"],turnover=r["funding"]["turnover"],
                            stock_weight=r["weights"][case.issue],market_weight=r["weights"][case.benchmark],
                            stock=stock,market=market,cash=actual["cash_return"],miss=bool(a["stock_budget_miss_days"]),
                            hard=r["budget_counts"]["hard_breaches"]>0,
                            reserve=r["budget_counts"]["reserve_breaches"]>0,
                            loss_probability=r["assumed_loss_mass"],brier=a["brier"],
                            worst_contribution=a["worst_stock_contribution"]))
            paths.append(path[["day","stock","market","cash","gap","dividend"]].assign(
                cik=case.cik,origin=case.observed_on))
    panel, ledger = pd.DataFrame(rows),pd.DataFrame(actions)
    if not rows or len(ledger)!=6*len(panel):
        raise ValueError("no complete decision records")
    for f,name in [(panel,"scored"),(ledger,"actions"),(pd.concat(paths),"paths")]:
        f.to_parquet(out/(name+".parquet"),index=False)
    ledger.to_csv(out/"actions.csv",index=False)
    (out/"missing.json").write_text(json.dumps(missing,indent=2))
    passed = panel[panel.hold_within]
    return dict(origins=len(items),observed=len(panel),issuers=panel.cik.nunique(),
                dates=panel.day.nunique(),actions=len(ledger),missing=dict(Counter(m["reason"] for m in missing)),
                compliant_holds=len(passed),missed_holds=int(passed.missed.sum()),
                near_8k=int(passed.near_8k.sum()),stock_brier=panel.brier.mean(),constant_brier=.25,
                strict_origins=0,action="NO_ACTION",execution_allowed=False,
                comparisons=ledger.groupby("action").agg(mean=("net","mean"),cost=("cost","mean"),
                    turnover=("turnover","mean"),expected=("expected","mean"),utility=("utility","mean"),
                    shortfall=("shortfall","mean"),hard=("hard","sum"),reserve=("reserve","sum"),
                    miss=("miss","sum"),brier=("brier","mean")).to_dict("index"))
