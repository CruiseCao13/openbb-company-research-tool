"""Supplemental ratio comparison on a fixed universe. Never resolves a quarantine."""
import json
import pandas as pd
from panel import connect, session_index
from research.panel import archives
from research.panel.reconciliation import LIMITS


def unpack(raw,out):
    archives.build(raw/"quotes",out,"marjanovic")
    result = json.loads((out/"marjanovic.json").read_text())
    return dict(rows=result["rows"],files=result["file_count"],sha256=result["sha256"],
                lineage="unverified",independent_certifications=0)


def compare(db, limit):
    db.execute("""
        create temp table disagreement as
        with aux as (
            select ticker,date as day,close as other from third where close>0
            qualify count(*) over(partition by ticker,date)=1
        ), paired as (
            select b.*,aux.other, c.s, lag(c.s) over w prev_s,
              lag(b.close) over w p, lag(b.reference_close) over w r,
              lag(aux.other) over w q from bars b
              left join calendar c using(day) left join aux using(ticker,day)
            window w as (partition by b.ticker order by b.day)
        ), distances as (
            select *,1e4*abs(close/p-other/q) primary_bp,
                   1e4*abs(reference_close/r-other/q) secondary_bp
            from paired where diff_bp>?
        )
        select *,case
          when s is null or prev_s is null or s-prev_s<>1 then 'calendar_gap'
          when factor or dividend is null or dividend<>0 then 'corporate_action'
          when q is null or other is null or least(q,other,p,r,close,reference_close)<=0 then 'missing'
          when primary_bp<=? and secondary_bp<=? then 'both'
          when primary_bp<=? then 'primary_only'
          when secondary_bp<=? then 'comparison_only'
          else 'neither' end as alignment
        from distances
    """,[limit]*5)
    return db.sql("""select day,ticker,alignment,diff_bp,primary_bp,secondary_bp from disagreement
                     order by day,ticker""").df()


def inspect(root,out):
    with connect() as db:
        db.read_parquet(str(root/"third_quotes/marjanovic.parquet")).create_view("third")
        db.read_parquet(str(root/"market/bars.parquet")).create_view("initial")
        db.read_parquet(str(root/"extra_prices/bars.parquet")).create_view("extended")
        db.execute("""create temp view bars as select * from initial union all by name
                      select * from extended anti join (select distinct ticker from initial) using(ticker)""")
        idx = session_index()
        db.register("calendar",pd.DataFrame({"day":idx,"s":range(len(idx))}))
        result = compare(db,LIMITS["price_bp"])
        expected = sum(json.loads((root/name/"result.json").read_text())[key]
                       for name,key in [("market","return_disputes"),("extra_prices","disputes")])
        if len(result)!=expected or result.duplicated(["ticker","day"]).any():
            raise ValueError("incomplete or duplicated disputes")
        result.to_parquet(out/"distances.parquet",index=False)
    return dict(disputed=len(result),by_alignment=result.alignment.value_counts().to_dict(),
        dates={s:result[result.day==pd.Timestamp(s)].alignment.value_counts().to_dict()
               for s in ("2017-08-01","2017-08-02")},released=0,independent_certifications=0,
        action="NO_ACTION")
