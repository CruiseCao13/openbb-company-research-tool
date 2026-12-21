"""Historical joins. Current symbol mappings only seed candidate links."""
import pandas as pd

from panel import connect, replay, session_index
from research.panel.manager import link
from research.panel.reconciliation import LIMITS


def market(raw, archive, out):
    yf = raw / "yahoo-finance-data"
    h = raw / "sec-13f-holdings"
    idx = session_index()
    ff = replay(raw, "ff5_daily")
    if not ff.index.equals(idx) or ff[["Mkt-RF","RF"]].isna().any().any():
        raise ValueError("incomplete benchmark history")
    ff.index.name = "date"
    ff.reset_index().to_parquet(out / "factors.parquet", index=False)
    with connect() as db:
        db.register("calendar", pd.DataFrame({"day":idx}))
        db.read_parquet(str(archive / "filings.parquet")).create_view("filings")
        for tbl in ["prices","split_events","dividend_events","profile"]:
            db.read_parquet(str(yf / f"stock_{tbl}.parquet")).create_view(tbl)
        for tbl in ["holdings","quarters"]:
            db.read_csv(str(h / f"{tbl}.csv"), all_varchar=True, quotechar='"',
                        escapechar='"').create_view(tbl)
        # Exclude options, truncated portfolios and amended or combined snapshots.
        managers = db.sql("""
            select h.cik as manager, h.period::date quarter_end, h.filed::date reported,
                q.accession filing_13f, h.cusip, h.issuer, h.class share_class,
                h.shares::bigint shares, h.value_usd::double value_usd
            from holdings h join quarters q using(fund_slug,cik,period,filed,form)
            where h.form='13F-HR' and q.filings_merged='1' and q.truncated_to is null
              and h.put_call is null and h.share_type='SH' and h.is_other='False'
              and h.class in ('COM','COM NEW','CL A','CL B','COM CL A','COM CL B')
              and h.shares::bigint>0 and h.value_usd::double>0
              and h.period between '2014-01-01' and '2019-12-31'
              and h.filed::date-h.period::date between 1 and 90
              and regexp_full_match(h.cusip, '[A-Z0-9]{9}')
        """).df()
        managers.to_parquet(out/"positions.parquet", index=False)
        ids = db.sql("""
            select ticker, cik, name, period, greatest(accepted::date,filed) available_after,
                   ticker || ':' || cik as security_id, filed as start_date, null::date end_date,
                   count(*) over(partition by accession)>1 as collision
            from filings where form='10-K' and period<=filed and accepted>=period
              and regexp_full_match(cik,'[0-9]{10}')
        """).df()
        db.sql("""
            with q as (select max(day)::date as d from calendar where year(day) between 2014 and 2019
                       group by year(day),quarter(day))
            select symbol ticker, report_date::date as date, close::double as close
            from prices join q on q.d=report_date::date
            qualify count(*) over(partition by symbol,report_date)=1
        """).write_parquet(str(out/"marks.parquet"))
        # Manager adapter uses reported dates only to order filings. Eligibility starts strictly later.
        managers["accepted"] = managers.reported
        managers["original_expires"] = pd.NaT
        linked = [link(m, ids, out/"marks.parquet") for _,m in managers.groupby("manager")]
        links = pd.concat(linked, ignore_index=True)
        links.to_parquet(out/"links.parquet",index=False)
        db.register("links",links)
        db.read_csv(str(raw / "iex.csv")).create_view("comparison")
        db.sql("""
            select symbol as ticker,sector from profile where sector is not null
            qualify count(*) over(partition by symbol)=1
        """).write_parquet(str(out/"sectors.parquet"))
        db.read_parquet(str(raw/"edgar_xbrl_companyfacts/EntityCommonStockSharesOutstanding.parquet")).create_view("cover")
        db.sql("""
            select regexp_extract(source_folder,'^CIK([0-9]{10})_',1) as cik, accn as accession,
                   filed::date filed, "end"::date as share_date, val_text::double as cover_shares
            from cover where form='10-K' and unit='shares' and filed between '2010-01-01' and '2021-12-31'
        """).write_parquet(str(out/"cover.parquet"))
        db.execute("""
            create temp table bars as
            with divs as (select symbol,report_date,count(*) n,max(amount)::double cash
                          from dividend_events group by all),
            splits as (select distinct symbol,report_date from split_events),
            chk as (select name as symbol,date as day,close as px,volume as vol
                    from comparison qualify count(*) over(partition by name,date)=1),
            obs as (select p.symbol ticker, p.report_date::date as day,p.open::double as open,
                   p.close::double as close,p.volume::double as volume,
                   case when d.n is null then 0.0 when d.n=1 then d.cash end dividend,
                   s.symbol is not null as factor, chk.px reference_close, chk.vol reference_volume
                   from prices p left join divs d using(symbol,report_date)
                   left join splits s using(symbol,report_date)
                   left join chk on p.symbol=chk.symbol and p.report_date::date=chk.day
                   where p.report_date between '2013-01-01' and '2020-12-31'
                     and p.symbol in (select distinct ticker from links)
                   qualify count(*) over(partition by p.symbol,p.report_date)=1)
            select *,abs(1e4*(close/lag(close) over w-reference_close/lag(reference_close) over w)) diff_bp,
                   abs(reference_close-close) close_gap, abs(volume/nullif(reference_volume,0)-1) vol_gap
            from obs window w as (partition by ticker order by day)
        """)
        db.sql("select * from bars order by ticker,day").write_parquet(str(out/"bars.parquet"),compression="zstd")
        audit = db.sql("""select count(*), count(diff_bp), countif(diff_bp>?), countif(close_gap>?),
                      countif(vol_gap>?), countif(dividend>0),countif(factor) from bars""",
                      params=[LIMITS["price_bp"],LIMITS["close_usd"],LIMITS["volume_rel"]]).fetchone()
    return dict(factor_sessions=len(idx), managers=managers.manager.nunique(), positions=len(managers),
                marks=len(links), linked_issuers=links.cik.nunique(), independent_certifications=0,
                **dict(zip(("bars","overlap","return_disputes","close_disputes","volume_disputes",
                            "observed_dividends","observed_factors"),audit,strict=True)))
