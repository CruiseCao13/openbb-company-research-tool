"""Check filing dates separately from the less complete timestamp and item feeds."""
import pandas as pd

from panel import connect
from score import read_seals


def counts(db, sql):
    series = db.sql(sql).df().iloc[0]
    if series.isna().any():
        raise ValueError("undefined coverage")
    return {k:int(v) for k,v in series.items()}


def check(root, out):
    seals = read_seals(root)
    active = pd.DataFrame([dict(cik=row["case"]["cik"], accession=row["case"]["accession"],
        origin=pd.Timestamp(row["case"]["observed_on"]), end_day=pd.Timestamp(row["case"]["horizon_end"]),
        institution_accession=row["record"]["evidence"]["filing_13f"]) for row in seals])
    with connect() as db:
        db.register("sealed", active)
        for key, path in (("idx","filing_index/index"), ("m","master/master"),
                          ("annual","fundamentals/drivers"),
                          ("miss","audit/misses"), ("events","archive/filings"),
                          ("candidates","candidates/candidates")):
            db.read_parquet(str(root/(path+".parquet"))).create_view(key)
        db.execute("""
            create temp table orig as
              select cik,accession,count(*) n,min(filed) filed,min(period) period,
                min(try_cast(left(accepted_text,10) as date)) accepted_date
              from idx where form='10-K' group by cik,accession
        """)
        db.execute("""
            create temp table dates as
            select cik, accession, count(*) n,min(filed) filed from m where form='10-K'
            group by cik, accession
        """)
        clocks = counts(db, """
            select count(*) drivers, count(*) filter(where d.n is null) master_unmatched,
                count(*) filter(where d.n>1) master_ambiguous,
                count(*) filter(where d.n=1 and d.filed<>a.filed) master_date_mismatch,
                count(*) filter(where i.n is null) detail_unmatched,
                count(*) filter(where i.n>1) detail_ambiguous,
                count(*) filter(where i.n=1 and i.period is distinct from a.period) detail_period_mismatch,
                count(*) filter(where i.n=1 and (i.accepted_date is null or
                    greatest(i.accepted_date,i.filed)>=a.available_from)) detail_availability_flags
            from annual a left join orig i using(cik,accession) left join dates d using(cik,accession)
        """)
        amendments = counts(db, """
            with amended as (select distinct cik,accession from m where form='10-K/A'),
            before as (select distinct cik,accession from events where form='10-K/A')
            select count(*) matched_population_amendments,
                   count(*) filter(where b.accession is null) absent_in_first_mirror
              from amended a join (select distinct cik from annual) d using(cik)
              left join before b using(cik,accession)
        """)
        db.execute("""
            create temp table flags as
            select s.*, d.n is distinct from 1 or d.filed is distinct from a.filed as master_flag,
              i.n is distinct from 1 or i.filed is distinct from a.filed
                or i.period is distinct from a.period or i.accepted_date is null
                or greatest(i.accepted_date,i.filed)>=a.available_from as timing_flag,
              exists(select 1 from idx x where x.cik=s.cik and x.form='10-K/A'
                and x.period=a.period and x.filed between a.filed and s.origin) as amendment_flag,
              exists(select 1 from m x where x.cik=s.cik and x.form in ('25-NSE','25')
                and x.filed between s.origin-interval 1 year and s.end_day) as notice_flag,
              exists(select 1 from m x where x.form='13F-HR' and x.accession=s.institution_accession
                and x.filed<s.origin) as prior_manager_filing
            from sealed s join annual a using(cik,accession) left join orig i using(cik,accession)
              left join dates d using(cik,accession)
        """)
        db.sql("select * from flags order by origin,cik").write_parquet(str(out/"review.parquet"))
        coverage = counts(db, """select count(*) as origins, count(*) filter(where master_flag) master_date_flags,
            count(*) filter(where timing_flag) detail_timing_unresolved,
            count(*) filter(where amendment_flag) amendment, count(*) filter(where notice_flag) notices,
            count(*) filter(where not prior_manager_filing) missing_prior_manager_filing from flags""")
        if coverage["origins"]!=len(seals):
            raise ValueError("issuer or accession changed during reconciliation")
        notices = counts(db, """select count(distinct accession) as filing_count,
            count(distinct cik) as candidate_ciks from m join
              (select distinct cik from candidates) c using(cik)
            where form in ('25-NSE','25') and filed between '2014-01-01' and '2020-12-31'""")
        alerts = counts(db, """
            select count(distinct s.origin::varchar||s.cik) as annual_amendment_watch
            from sealed s join annual a using(cik,accession)
            join m x on (x.cik=s.cik and x.form='10-K/A' and x.filed between a.filed and s.origin)
            """)
        db.execute("""
            create temp table checks as
            select m.cik,m.origin,m.day,m.opening_alone,
                count(distinct x.accession) as filings,
                count(distinct x.accession) filter(where x.results_item) as results_filings,
                count(distinct x.accession) filter(where x.listing_item) as listing_filings
            from miss m left join idx x on x.cik=m.cik and x.form='8-K'
              and abs(date_diff('day',x.filed,m.day))<=1
            group by m.cik,m.origin,m.day,m.opening_alone
        """)
        db.sql("select * from checks order by day,cik").write_parquet(str(out/"event_review.parquet"))
        news = counts(db, """select count(*) worst_days,count(*) filter(where filings>0) nearby_filing,
            count(*) filter(where results_filings>0) nearby_results_item,count(*) filter(where listing_filings>0) nearby_listing_item,
            count(*) filter(where results_filings>0 and opening_alone) opening_and_results from checks""")
    return dict(clocks=clocks, amendments=amendments, screening=alerts, sealed=coverage, notices=notices, news=news,
                execution_allowed=False, action="NO_ACTION", authenticated_settlements=0)
