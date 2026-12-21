"""Compare breach dates with concurrent risk sets and trace unmatched SEC facts."""
from collections import Counter
import csv
from pathlib import Path
import tempfile
from zipfile import ZipFile

import numpy as np
import pandas as pd

from census import member, tab
from panel import connect,session_index
from research.panel import settlements
from research.panel.checks import digest

BOOKS = ("score","extended_score","pool_score","close_tier1","close_tier2")


def limits(action, path):
    g = path.sort_values("day")
    if len(g)!=21 or g.day.duplicated().any() or str(pd.Timestamp(g.day.iloc[-1]).date())!=action.end:
        raise ValueError("incomplete exposure")
    returns = g[["stock","market","cash"]].to_numpy()
    amount = [action.stock_weight,action.market_weight,
              1-action.cost-action.stock_weight-action.market_weight]
    before = np.vstack([np.ones(3),(1+returns[:-1]).cumprod(axis=0)])*amount
    daily = -returns[:,0]*before[:,0]/before.sum(axis=1)
    if (not np.isfinite(daily).all() or abs(max(daily)-action.worst_contribution)>1e-10
            or bool(max(daily)>.005)!=bool(action.miss)):
        raise ValueError("different risk outcomes")
    return g.day.iloc[daily.argmax()]


def label(confirmed,missing,nearby):
    if confirmed:
        return "results_item"
    if missing:
        return "unknown_item"
    return "other_8k" if nearby else "no_nearby_filing"


def events(root,out):
    actions = pd.concat([pd.read_parquet(root/k/"actions.parquet") for k in BOOKS],ignore_index=True)
    holds = actions[(actions.action=="hold") & ~actions.hard].copy()
    paths = pd.concat([pd.read_parquet(root/k/"paths.parquet") for k in BOOKS],ignore_index=True)
    books = dict(tuple(paths.groupby(["cik","origin"])))
    if holds.duplicated(["cik","day"]).any():
        raise ValueError("duplicate book")
    holds["worst"] = [limits(r,books[(r.cik,r.day)]) for r in holds.itertuples()]
    # All other compliant issuers on that formation date that never breached.
    # A reused control is a comparison slot, not another independent issuer.
    slots = []
    for n,r in enumerate(holds[holds.miss].itertuples()):
        control = holds[holds.day.eq(r.day) & ~holds.miss & holds.cik.ne(r.cik)]
        for issuer in [r.cik,*control.cik.tolist()]:
            if r.worst not in set(books[issuer,r.day].day):
                raise ValueError("unmatched session")
            slots.append(dict(pair=n,cik=issuer,origin=r.day,anchor=r.worst,breach=issuer==r.cik))
    risk = pd.DataFrame(slots)
    if risk.empty:
        raise ValueError("no breach dates")
    with connect() as db:
        db.register("risk",risk)
        for name,folder in (("m","master/master"),("idx","filing_index/index"),("a","primary_clocks/items")):
            db.read_parquet(str(root/(folder+".parquet"))).create_view(name)
        x = link_events(db)
    if len(x)!=len(risk):
        raise ValueError("incomplete event linkage")
    x["label"] = [label(r.hits,r.missing,r.nearby) for r in x.itertuples()]
    x["matched"] = x.groupby("pair").cik.transform("size")>1
    x.to_parquet(out/"events.parquet",index=False)
    return dict(compliant=len(holds),breaches=int(holds.miss.sum()),
        unpaired=int((~x.matched).sum()),all_breaches=x[x.breach].label.value_counts().to_dict(),
        paired_breaches=x[x.matched & x.breach].label.value_counts().to_dict(),
        control_slots=x[~x.breach].label.value_counts().to_dict(),
        distinct_control_books=len(x[~x.breach].drop_duplicates(["cik","origin"])),
        action="NO_ACTION")


def link_events(db):
    return db.sql("""
            with confirmed as (select distinct cik,accession from a where item_confirmed),
            indexed as (
              select cik,accession,filed,
                case when count(*)=1 and count(nullif(trim(items),''))=1 then bool_or(results_item) end as item
                from idx where form='8-K' group by cik,accession,filed
            )
            select r.*,count(m.accession) nearby,
              count(*) filter(where i.item or c.accession is not null) as hits,
              count(*) filter(where m.accession is not null and i.item is null and c.accession is null) as missing
            from risk r left join m on r.cik=m.cik and m.form='8-K'
                          and abs(date_diff('day',r.anchor,m.filed))<=1
             left join indexed i on m.cik=i.cik and m.accession=i.accession and m.filed=i.filed
             left join confirmed c on m.cik=c.cik and m.accession=c.accession
            group by all order by r.pair,r.cik
        """).df()


def missing_facts(root,raw,out):
    from census import SIZES
    from worker import read
    gaps = []
    for q in SIZES:
        folder = root/("statements_"+q)
        x = pd.read_parquet(folder/"checked.parquet")
        g = x[x.observed.isna()!=x.amount.isna()].copy()
        g["quarter"] = q
        g["numeric_rows"] = None
        current = set(g[g.amount.isna()].accession)
        if current:
            archive = raw/f"statement-checks/{q}.json.capture"
            if digest(archive)!=read(folder/"result.json")["sha256"]:
                raise ValueError("changed archive")
            with tempfile.TemporaryDirectory(dir=out) as work, ZipFile(archive) as z:
                path = Path(work)/"num.tsv"
                tab(z,member(z,q),path,"num")
                with path.open() as f:
                    counts = Counter(line.split("\t",1)[0] for line in f)
                g.loc[g.amount.isna(),"numeric_rows"] = g.loc[g.amount.isna(),"accession"].map(counts)
        gaps.append(g)
    y = pd.concat(gaps,ignore_index=True)
    d = pd.read_parquet(root/"fundamentals/drivers.parquet",columns=["cik","accession","capex_status"])
    y = y.merge(d,on=["cik","accession"],validate="many_to_one")
    rejected = y.field.eq("capex") & y.amount.lt(0) & y.capex_status.eq("invalid")
    absent = y.amount.isna() & y.numeric_rows.eq(0)
    y.to_parquet(out/"gaps.parquet",index=False)
    return dict(unmatched=len(y),negative_capex=int(rejected.sum()),no_numeric_rows=int(absent.sum()),
                rejected_origins=y[rejected].accession.nunique(),
                missing_fields=y[absent].field.value_counts().to_dict(),
                filings_without_numeric_rows=y[absent].accession.nunique(),
                unexplained=int((~rejected & ~absent).sum()),replacements=0,action="NO_ACTION")


def exits(root,raw,out):
    path = Path(settlements.__file__).with_name("settlement_sources.csv")
    if settlements.digest(path.read_bytes().replace(b"\r\n",b"\n"))!=settlements.SOURCE_HASH:
        raise ValueError("unknown settlement register")
    with path.open() as f:
        docs = list(csv.DictReader(f))
    originals = {settlements.digest(d["url"].encode()):d["sha256"] for d in docs}
    available = {p.name for p in raw.rglob("*") if p.name in originals and p.is_file()
                 and digest(p)==originals[p.name]}
    terms = [d for d in docs if d["kind"]!="plan_only"]
    if len({d["security_id"] for d in terms})!=len(terms):
        raise ValueError("ambiguous legal terms")
    if any(settlements.gross_exit_return(t,None,None) is not None for t in terms):
        raise ValueError("unverified payout")
    dates = session_index()
    rows = []
    for t in terms:
        effective = pd.Timestamp(t["effective"])
        prior = dates[dates.searchsorted(effective)-1]
        rows.append(dict(accession=t["accession"],prior_session=prior,effective=effective,
            kind=t["kind"],after_effective=pd.Timestamp(t["accepted_utc"]).date()>effective.date(),
            original_present=settlements.digest(t["url"].encode()) in available))
    audit = pd.DataFrame(rows)
    audit.to_parquet(out/"calendar.parquet",index=False)
    return dict(register_documents=len(docs),issues=len(terms),verified_local_bodies=len(available),
                terms_filed_after_effective_day=int(audit.after_effective.sum()),
                distinct_prior_sessions=audit.prior_session.nunique(),
                missing_originals=len(originals)-len(available),types=dict(Counter(t["kind"] for t in terms)),
                authenticated_exit_returns=0,action="NO_ACTION")
