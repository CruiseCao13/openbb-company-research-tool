"""Formation-only gates for a separate historical reconstruction."""
from pathlib import Path
from collections import Counter
from types import SimpleNamespace
import json

import numpy as np
import pandas as pd
from panel import connect, session_index
from cash import consecutive

from research.core.finance import total_wealth
from research.decision.context import _values, DRIVERS
from research.decision.historical import _case, _policy, _write
from research.decision.review import compare
from research.panel import manager
from research.panel.checks import digest
from research.panel.reconciliation import LIMITS
from research.valuation.model import _read, _estimate
from research.valuation.pricing import SEED, DRAWS


def checkpoints(idx):
    series = pd.Series(idx,index=idx)
    last = series.groupby(idx.to_period("M")).max()
    return last[(last.dt.year.between(2015,2019)) & last.dt.month.isin([3,6,9,11])].tolist()


def links_at(links, day, start):
    """Require continuous evidence from the same manager before the window started."""
    keys = ["manager","ticker","cik","cusip","share_class"]
    known = links[links.reported < day].sort_values(["quarter_end","reported"])
    recent = known.groupby(keys).tail(3).copy()
    g = recent.groupby(keys)
    recent["n"] = g.reported.transform("size")
    recent["earliest"] = g.reported.transform("min")
    recent["span"] = (g.quarter_end.transform("max")-g.quarter_end.transform("min")).dt.days
    recent["distinct"] = g.quarter_end.transform("nunique")
    latest = recent.drop_duplicates(keys,keep="last")
    ok = latest[(latest.n==3) & (latest.distinct==3) & latest.span.between(180,184)
                & (latest.earliest < start) & ((day-latest.reported).dt.days <= 100)
                & ((day-latest.date).dt.days <= 180) & latest.share_delta_pct.notna()].copy()
    if ok.empty:
        return ok
    # Only one dated mapping per CIK, class and ticker. Do not choose a manager by returns.
    unique = known[["ticker","cik","cusip","share_class"]].drop_duplicates()
    bad = unique[unique.duplicated("cik",False) | unique.duplicated("cusip",False)
                 | unique.duplicated("ticker",False)]
    return ok[~ok.cik.isin(bad.cik)].sort_values("manager").drop_duplicates("cik")


def filings_at(annual, day):
    public = annual[(annual.filed < day) & (annual.accepted < day)]
    current = public[public.period == public.groupby("cik").period.transform("max")]
    return current[~current.duplicated("cik",False) & ~current.duplicated("ticker",False)]


def quotes(frame, dates):
    """No price fills, carry-forwards, repeated split adjustment or known material conflicts."""
    x = frame.reindex(dates)
    cols = ["open","close","volume","dividend"]
    if not np.isfinite(x[cols].to_numpy()).all() or (x[cols[:3]]<=0).any().any() or (x.dividend<0).any():
        return None, "missing_quote_or_action"
    if x.factor.any():
        return None, "share_basis_change"
    if (x.diff_bp.iloc[1:] > LIMITS["price_bp"]).any():
        return None, "material_return_conflict"
    x = x.copy()
    x["split_ratio"] = 1.
    x["wealth"] = total_wealth(x,basis="split_adjusted")
    x["stock_return"] = x.wealth.pct_change(fill_method=None)
    x["dollars"] = x.close*x.volume
    return x,None


def identify(root, out):
    idx = session_index()
    market = root/"market"
    links = pd.read_parquet(market/"links.parquet")
    sectors = pd.read_parquet(market/"sectors.parquet")
    cover = pd.read_parquet(market/"cover.parquet")
    for col in ["filed","share_date"]:
        cover[col] = pd.to_datetime(cover[col])
    cover = cover.drop_duplicates()
    cover = cover[~cover.duplicated(["cik","accession"],False)]
    forms = pd.read_parquet(root/"archive/filings.parquet",filters=[("form","=","10-K")])
    for col in ["filed","period","accepted"]:
        forms[col] = pd.to_datetime(forms[col])
    facts = pd.read_parquet(root/"fundamentals/drivers.parquet")
    active = facts.merge(cover, on=["cik","accession","filed"],validate="one_to_one")
    moves = pd.read_csv(Path(manager.__file__).with_name("transitions.csv"),dtype=str)
    rows, audit = [], []
    for day in checkpoints(idx):
        start = idx[idx.get_loc(day)-126]
        now = links_at(links,day,start)
        current = filings_at(forms, day)
        linked = now.merge(current[["ticker","cik","accession","name"]],on=["cik","ticker"],
                           suffixes=("_mark",""),validate="one_to_one")
        linked = linked[linked.name.map(manager.normalize).eq(linked.key)]
        x = linked[["ticker","cik","cusip","share_class","filing_13f","reported","manager",
                    "accession","earliest","share_delta_pct","mark_error_usd"]].merge(
                        active,on=["cik","accession"],validate="one_to_one").merge(
                            sectors,on="ticker",validate="one_to_one")
        y = x[(x.available_from<=day) & (x.censor_from.isna() | (x.censor_from>day))
              & x.share_date.between(x.fiscal_end,x.filed) & x.shares.gt(0)
              & (x.cover_shares/x.shares-1).abs().le(.10) & x.cfo.gt(x.capex) & x.capex.ge(0)
              & (day-x.fiscal_end).dt.days.between(1,363)
              & ~x.sector.isin(["","Financial Services","Real Estate"])
              & ~x.ticker.isin(moves.ticker)].copy()
        y["day"] = day
        y["security_id"] = "provisional:"+y.cik+":"+y.cusip
        rows.append(y)
        audit.append(dict(day=str(day.date()),continuous_marks=len(now),dated_filing=len(linked),
                          with_cover=len(x),screened=len(y)))
    eligible = pd.concat(rows,ignore_index=True)
    if eligible.duplicated(["cik","day"]).any():
        raise ValueError("duplicate origins")
    eligible.sort_values(["day","cik"]).to_parquet(out/"candidates.parquet",index=False)
    return dict(eligible=len(eligible),issuers=eligible.cik.nunique(),cascade=audit)


def lock_year(root, candidates, out, year):
    idx = session_index()
    policy = _policy()
    issuers = _read(root/"fundamentals/drivers.parquet")
    ff = pd.read_parquet(root/"market/factors.parquet").set_index("date")
    ff["market_return"] = ff["Mkt-RF"]+ff.RF
    ff["rf"] = ff.RF
    cohort = pd.read_parquet(candidates/"candidates.parquet")
    cohort = cohort[cohort.day.dt.year==year]
    shocks = np.random.default_rng(SEED).triangular(-1.,0.,1.,DRAWS)
    inventory, skips = [], []
    with connect() as db:
        db.register("calendar",pd.DataFrame({"day":idx}))
        db.register("ff_ff5_daily",ff.reset_index())
        db.read_parquet(str(root/"market/bars.parquet")).create_view("bars")
        for ticker, group in cohort.groupby("ticker"):
            frame = db.execute("select * from bars where ticker=? order by day",[ticker]).df().set_index("day")
            for row in group.itertuples():
                sid, day = row.security_id,row.day
                key = dict(issue=sid,day=str(day.date()),accession=row.accession)
                i = idx.get_loc(day)
                history = consecutive(issuers[row.cik],day)
                if len(history)<2 or history.iloc[-1].accession!=row.accession:
                    skips.append(dict(**key,reason="insufficient_history"))
                    continue
                past, reason = quotes(frame,idx[i-253:i+1])
                if reason:
                    skips.append(dict(**key,reason=reason))
                    continue
                db.register("daily",pd.DataFrame(dict(day=past.index,security_id=sid,
                                                     archive_adjusted=past.wealth.to_numpy())))
                data = SimpleNamespace(**row._asdict(),archive_close=float(past.close.iloc[-1]))
                estimate, _ = _estimate(db,data,history,shocks)
                db.unregister("daily")
                if estimate["forecast_status"]!="forecast" or estimate["status"]=="unpriced":
                    skips.append(dict(**key,reason="unpriced_or_forecast_unavailable",
                                 details=[estimate[k] for k in ("forecast_status","fcff_status","fcfe_status")]))
                    continue
                risk = past.tail(127).reset_index().rename(columns={"index":"day"})
                risk["day"] = risk.day.astype("datetime64[ns]")
                for field in ("security_id","cik","cusip","share_class"):
                    risk[field] = getattr(row,field)
                risk["class_match"] = (row.earliest < risk.day.iloc[0] and row.reported < day
                                       and row.mark_error_usd<=.02 and bool(row.share_class))
                risk["observed_on"] = day
                joint = ff.loc[idx[i-125:i+1],["market_return","rf"]].rename_axis("day").reset_index()
                data.as_of, data.price = idx[i+1], data.archive_close
                case = _case(data,risk,joint,idx[i+22],policy)
                proof = dict(issue=sid,cik=row.cik,accession=row.accession,observed_on=case.observed_on,
                             filing_available_from=str(row.available_from.date()),filing_13f=row.filing_13f,
                             blockers=["unverified_class_and_listing_history","incomplete_exit_history",
                                       "unverified_adjustments_and_upstream","retrospective_universe",
                                       "assumed_scenarios_and_costs","incomplete_126_session_verification"],
                             auxiliary=[],for_ownership=[],against_ownership=[])
                _values(case,pd.Series(estimate),{k:estimate[k] for k in DRIVERS},proof)
                if not proof.get("bounded_paths"):
                    skips.append(dict(**key,reason="no_bounded_path"))
                    continue
                proof["reference_return_days"] = int(past.diff_bp.tail(126).notna().sum())
                record = compare(case,proof)
                if record["action"]!="NO_ACTION" or record["execution_allowed"] or not record["current_review"]["current"]:
                    raise ValueError("invalid risk record")
                w = past.tail(126)
                path = "fcff" if "fcff" in proof["bounded_paths"] else "fcfe"
                predictors = dict(volatility=w.stock_return.std(), manager_change=row.share_delta_pct,
                                  illiquidity=np.log((w.stock_return.abs()/w.dollars).tail(20).median()+1e-18),
                                  activity=w.dollars.tail(20).mean()/w.dollars.mean()-1,
                                  gap=estimate[path+"_per_share"]/case.price-1)
                name = f"{row.cik}-{day.date()}.json"
                receipt = _write(out/name,dict(case=case.model_dump(),record=record,ticker=ticker,
                                 predictors=predictors,estimate=estimate))
                inventory.append(dict(file=name,sha256=receipt))
    _write(out/"exclusions.json",skips)
    return dict(year=year,candidates=len(cohort),sealed=len(inventory),manifest=inventory,
                exclusions=dict(Counter(x["reason"] for x in skips)))
