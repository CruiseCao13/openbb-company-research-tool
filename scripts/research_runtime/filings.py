"""Post-score filing reconciliation. A notice cannot establish a trading or payment date."""
import json
from pathlib import Path

import pandas as pd

from panel import connect
from research.panel.checks import digest
from score import read_seals

MANIFEST = Path(__file__).with_name("filing-index.json")


def files(raw):
    checked = []
    sources = json.loads(MANIFEST.read_text())
    if len(sources)!=16:
        raise ValueError("incomplete index manifest")
    for name, item in sources.items():
        path = raw/"kl3m-index-edgar-filings"/name
        if not path.is_file() or path.stat().st_size!=item["bytes"] or digest(path)!=item["sha256"]:
            raise ValueError("missing or damaged index " + name)
        checked.append(str(path))
    return checked


def counts(db, sql):
    return {k:int(v) for k,v in db.sql(sql).df().iloc[0].items()}


def extract(raw, out):
    with connect() as db:
        db.read_parquet(files(raw)).create_view("edgar")
        # Avoid joining on current ticker, names or exchange. Preserve duplicate roles.
        db.sql("""
            select distinct lpad(cik,10,'0') cik, accessionNumber accession,
              filingDate::date filed, try_cast(reportDate as date) period,
              form, acceptanceDateTime accepted_text, items,
              list_contains(string_split(replace(items,' ',''),','),'2.02') results_item,
              list_contains(string_split(replace(items,' ',''),','),'3.01') listing_item
            from edgar
            where form in ('10-K','10-K/A','8-K','8-K/A','25','25/A','25-NSE','25-NSE/A',
                           '15-12G','15-15D','15-12B','13F-HR','13F-HR/A')
              and filingDate between '2010-01-01' and '2021-12-31'
              and regexp_full_match(cik,'[0-9]{1,10}')
              and regexp_full_match(accessionNumber,'[0-9]{10}-[0-9]{2}-[0-9]{6}')
            order by form,accession,cik,filed,period,accepted_text,items
        """).write_parquet(str(out/"index.parquet"), compression="zstd")
        db.read_parquet(str(out/"index.parquet")).create_view("idx")
        by_form = db.sql("""select form, count(*) as records, count(distinct accession) accessions,
                         count(distinct cik) entities from idx group by form order by form""").df()
        return dict(by_form=by_form.to_dict("records"), authenticated_settlements=0,
                    independent_market_sources=0)


def check(root, out):
    seals = read_seals(root)
    active = pd.DataFrame([dict(cik=row["case"]["cik"], accession=row["case"]["accession"],
        origin=pd.Timestamp(row["case"]["observed_on"]), end_day=pd.Timestamp(row["case"]["horizon_end"]),
        institution_accession=row["record"]["evidence"]["filing_13f"]) for row in seals])
    with connect() as db:
        db.register("sealed", active)
        for key, path in (("idx","filing_index/index"), ("annual","fundamentals/drivers"),
                          ("miss","audit/misses"), ("events","archive/filings"),
                          ("candidates","candidates/candidates")):
            db.read_parquet(str(root/(path+".parquet"))).create_view(key)
        db.execute("""
            create temp table orig as
              select cik,accession,count(*) n,min(filed) filed,min(period) period,
                min(try_cast(left(accepted_text,10) as date)) accepted_date
              from idx where form='10-K' group by cik,accession
        """)
        clocks = counts(db, """
            select count(*) drivers, countif(i.n is null) unmatched, countif(i.n>1) ambiguous,
                countif(i.n=1 and i.filed<>a.filed) filing_date_mismatch,
                countif(i.n=1 and i.period is distinct from a.period) report_date_mismatch,
                countif(i.n=1 and (i.accepted_date is null or
                    greatest(i.accepted_date,i.filed)>=a.available_from)) availability_flag
            from annual a left join orig i using(cik,accession)
        """)
        amendments = counts(db, """
            with amended as (select distinct cik,accession from idx where form='10-K/A'),
            before as (select distinct cik,accession from events where form='10-K/A')
            select count(*) matched_population_amendments,
                   countif(b.accession is null) absent_in_first_mirror
              from amended a join (select distinct cik from annual) d using(cik)
              left join before b using(cik,accession)
        """)
        db.execute("""
            create temp table flags as
            select s.*, i.n is distinct from 1 or i.filed is distinct from a.filed
                or i.period is distinct from a.period or i.accepted_date is null
                or greatest(i.accepted_date,i.filed)>=a.available_from as timing_flag,
              exists(select 1 from idx x where x.cik=s.cik and x.form='10-K/A'
                and x.period=a.period and x.filed between a.filed and s.origin) as amendment_flag,
              exists(select 1 from idx x where x.cik=s.cik and x.form in ('25-NSE','25')
                and x.filed between s.origin-interval 1 year and s.end_day) as notice_flag,
              exists(select 1 from idx x where x.form='13F-HR' and x.accession=s.institution_accession
                and x.filed<s.origin) as prior_manager_filing
            from sealed s join annual a using(cik,accession) left join orig i using(cik,accession)
        """)
        db.sql("select * from flags order by origin,cik").write_parquet(str(out/"review.parquet"))
        coverage = counts(db, """select count(*) as origins, countif(timing_flag) timing,
            countif(amendment_flag) amendment, countif(notice_flag) notices,
            countif(not prior_manager_filing) missing_prior_manager_filing from flags""")
        if coverage["origins"]!=len(seals):
            raise ValueError("issuer or accession changed during reconciliation")
        notices = counts(db, """select count(distinct accession) as filing_count,
            count(distinct cik) as candidate_ciks from idx join
              (select distinct cik from candidates) c using(cik)
            where form in ('25-NSE','25') and filed between '2014-01-01' and '2020-12-31'""")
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
        news = counts(db, """select count(*) worst_days,countif(filings>0) nearby_filing,
            countif(results_filings>0) nearby_results_item,countif(listing_filings>0) nearby_listing_item,
            countif(results_filings>0 and opening_alone) opening_and_results from checks""")
    return dict(clocks=clocks, amendments=amendments, sealed=coverage, notices=notices, news=news,
                execution_allowed=False, action="NO_ACTION", authenticated_settlements=0)
