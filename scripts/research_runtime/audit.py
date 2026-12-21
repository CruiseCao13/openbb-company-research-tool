"""Post-score data quality diagnostics. Disagreements remain quarantined."""
from collections import Counter
import json

import numpy as np
import pandas as pd

from panel import connect, session_index
from research.panel.reconciliation import LIMITS
from score import read_seals


def audit(root, out):
    drops = []
    for year in range(2015, 2020):
        drops.extend(json.loads((root / f"lock{year}/exclusions.json").read_text()))
    reasons = Counter(r["reason"] for r in drops)
    parts = [r["details"] for r in drops if "details" in r]
    items = read_seals(root)
    missing = json.loads((root / "score/missing.json").read_text())
    lookup = {(s["case"]["cik"],s["case"]["observed_on"]):s for s in items}
    intervals = []
    for row in missing:
        item = lookup[row["cik"],row["day"]]
        intervals.append(dict(ticker=item["ticker"],entry=item["case"]["as_of"],finish=row["end"]))
    windows = pd.DataFrame(intervals, columns=["ticker","entry","finish"])
    with connect() as db:
        db.register("held", windows)
        db.register("calendar", pd.DataFrame({"day":session_index(), "i":range(len(session_index()))}))
        db.read_parquet(str(root / "market/bars.parquet")).create_view("bars")
        db.execute("""
            create temp table errors as
            with raw as (
              select *, lag(i) over w before_i, lead(i) over w after_i,
                     lag(close) over w p, lead(close) over w n,
                     lag(reference_close) over w rp, lead(reference_close) over w rn,
                     lead(diff_bp) over w next_bp
              from bars left join calendar using(day) window w as (partition by ticker order by day)
            )
            select *, case when before_i=i-1 and after_i=i+1 then
                      abs(1e4*(n/p-rn/rp)) end two_day_bp,
                   abs(1e4*(close/p-1)) main_abs_bp, abs(1e4*(reference_close/rp-1)) other_abs_bp
            from raw where diff_bp>?
        """, [LIMITS["price_bp"]])
        db.sql("select * from errors order by diff_bp desc,ticker,day").write_parquet(
            str(out / "disagreements.parquet"))
        incidents = db.execute("""
            select day::varchar as session, count(*) disputed, countif(two_day_bp<=?) reconverged,
                   countif(rp=reference_close) static_reference, countif(p=close) static_main,
                   max(diff_bp) peak_bp
            from errors group by day order by disputed desc,day limit 10
        """,[LIMITS["price_bp"]]).df()
        held = db.sql("""select day::varchar as session, count(*) conflicts, max(diff_bp) peak_bp
                      from errors join held using(ticker)
                      where day>entry::date and day<=finish::date group by day order by day""").df()
        quality = db.sql("""select count(*) disputed, count(distinct ticker) symbols,
            count(distinct day) as session_count,countif(dividend>0) on_dividend_date, countif(factor) on_split_date,
            countif(before_i<>i-1 or i is null or before_i is null) nonconsecutive,
            countif(diff_bp>100) over_100bp from errors""").df()
    # Opening gaps use raw prices. The daily loss test includes the distribution.
    paths = pd.read_parquet(root / "score/paths.parquet")
    actions = pd.read_parquet(root / "score/actions.parquet")
    misses, drawdowns = [], []
    for (cik, day), x in paths.groupby(["cik","origin"]):
        x = x.sort_values("day")
        records = actions[(actions.cik==cik) & (actions.day==day)]
        paths3 = (1+x[["stock","market","cash"]]).cumprod().to_numpy()
        for a in records.itertuples():
            amounts = [a.stock_weight, a.market_weight, 1-a.stock_weight-a.market_weight-a.cost]
            nav = np.r_[1.,sum(amounts),paths3 @ amounts]
            if abs(nav[-1]-1-a.net) > 1e-10:
                raise ArithmeticError("unreconciled book")
            drawdowns.append(dict(action=a.action, max_loss=float(max(1-nav/np.maximum.accumulate(nav)))))
            if a.action!="hold" or a.hard or not a.miss:
                continue
            weights = np.r_[1.,paths3[:-1,0]]*a.stock_weight/nav[1:-1]
            loss = -x.stock.to_numpy()*weights
            j = int(loss.argmax())
            if abs(loss[j]-a.worst_contribution)>1e-10:
                raise ArithmeticError("unreconciled contribution")
            misses.append(dict(cik=cik,origin=day,day=x.day.iloc[j],contribution=loss[j],
                               gap=x.gap.iloc[j],dividend=x.dividend.iloc[j],
                               opening_alone=bool(-x.gap.iloc[j]*weights[j]>.005)))
    m = pd.DataFrame(misses)
    m.to_parquet(out/"misses.parquet",index=False)
    return dict(excluded=dict(reasons), forecast=dict(Counter(x[0] for x in parts)),
                fcff=dict(Counter(x[1] for x in parts)), fcfe=dict(Counter(x[2] for x in parts)),
                disputes=quality.to_dict("records")[0], sessions=incidents.to_dict("records"),
                quarantined_sessions=held.to_dict("records"),
                reference_window_days=dict(Counter(
                    s["record"]["evidence"]["reference_return_days"] for s in items)),
                worst_day_diagnostics=dict(misses=len(m), opening_alone=sum(x["opening_alone"] for x in misses),
                    ex_dates=sum(x["dividend"]>0 for x in misses),
                    worst=max((x["contribution"] for x in misses), default=None)),
                within_window_drawdowns=pd.DataFrame(drawdowns).groupby("action").max_loss.agg(
                    ["mean","max"]).to_dict("index"), action="NO_ACTION")
