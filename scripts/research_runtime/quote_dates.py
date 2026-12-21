"""Detect whole-bar duplication in the secondary archive. Never repair a quote."""
import json
import pandas as pd

from panel import connect, session_index


def repeats(db):
    return db.sql("""
        with clean as (
            select i.name as ticker, i.date as day, c.s, i.open,i.high,i.low,i.close,i.volume
              from reference_bars i join calendar c on c.day=i.date
              semi join affected a on a.ticker=i.name
              where i.volume>0 and least(i.open,i.high,i.low,i.close)>0
              qualify count(*) over(partition by i.name,i.date)=1
        ), matches as (
            select q.ticker,q.day,t.s-q.s as displacement,
                   abs(t.volume::double/q.volume-1) as volume_gap
              from clean q join clean t using(ticker,open,high,low,close)
              where q.s<>t.s and abs(q.s-t.s)<=21
        )
        select q.ticker,q.day,count(displacement) as copies,
               min(displacement) as first_offset,max(displacement) as last_offset,
               min(volume_gap) as minimum_volume_gap
          from clean q left join matches m using(ticker,day)
          where q.day between '2017-01-01' and '2017-12-31'
          group by q.ticker,q.day order by q.ticker,q.day
    """).df()


def review(root,raw,out):
    x = pd.read_parquet(root/"triangulation/distances.parquet")
    anchor = pd.Timestamp("2017-08-01")
    affected = x.loc[x.day==anchor,["ticker"]]
    if affected.empty or affected.duplicated().any():
        raise ValueError("ambiguous disputed set")
    with connect() as db:
        idx = session_index()
        db.register("calendar",pd.DataFrame({"day":idx,"s":range(len(idx))}))
        db.register("affected",affected)
        db.read_csv(str(raw/"iex.csv")).create_view("reference_bars")
        result = repeats(db)
    event = result[result.day==anchor]
    if len(event)!=len(affected):
        raise ValueError("missing anchor")
    control = result[~result.day.isin([anchor,idx[idx.get_loc(anchor)+1]])]
    result.to_parquet(out/"duplication.parquet",index=False)
    quarantine = pd.DataFrame(json.loads((root/"score/missing.json").read_text()))
    sample = pd.read_parquet(root/"candidates/candidates.parquet",columns=["cik","day","ticker"])
    problems = quarantine[quarantine.reason=="material_return_conflict"].copy()
    problems["day"] = pd.to_datetime(problems.day)
    checked = problems.merge(sample,on=["cik","day"],validate="one_to_one")
    if len(checked)!=len(problems):
        raise ValueError("unlinked quarantine")
    checked = checked[(checked.day<anchor) & (pd.to_datetime(checked.end)>=anchor)].merge(
        event[["ticker","copies"]],on="ticker",validate="many_to_one")
    return dict(disputed=len(event),repeated=int(event.copies.gt(0).sum()),
        unique_next_session=int(((event.copies==1)&(event.first_offset==1)).sum()),
        controls=len(control),control_repeats=int(control.copies.gt(0).sum()),
        quarantined_checked=len(checked),quarantined_repeats=int(checked.copies.gt(0).sum()),
        independent_certifications=0,released=0,action="NO_ACTION")
