"""Additional historical managers with filing-day and amendment gates."""
import json
from pathlib import Path

import pandas as pd
from research.panel.manager import link
from panel import connect
from capture import acquire


def managers(root, raw, out):
    source = raw / "holdings"
    for y in range(2014, 2020):
        acquire(source,y)
    with connect() as db:
        db.read_parquet(str(source/"*-filings.parquet")).create_view("feed")
        db.read_parquet(str(root/"master/master.parquet")).create_view("m")
        db.read_parquet(str(root/"market/positions.parquet")).create_view("previous")
        db.execute("""
            create temp table originals as
            with reports as (
              select *, count(*) over(partition by manager_cik,period_of_report) n
              from feed where form_type='13F-HR' and not is_amendment
            ), changes as (
              select manager_cik,period_of_report,min(filing_date) expires
              from feed where form_type='13F-HR/A' group by all
            )
            select manager_cik as manager, period_of_report as quarter_end,
              accession_number filing_13f,filing_date as reported, table_entry_total,
              knowledge_estimated, expires as original_expires
            from reports f left join changes using(manager_cik,period_of_report)
            semi join m on m.accession=f.accession_number and m.form='13F-HR'
                  and m.filed=f.filing_date and m.cik=f.manager_cik
            anti join previous p on f.manager_cik=p.manager
            where n=1 and report_type='13F HOLDINGS REPORT'
              and other_included_managers_count=0 and not is_confidential_omitted
              and value_reported_units='thousands' and value_quality='ok'
              and control_totals_match and table_entry_total=rows_parsed
              and filing_date-period_of_report between 1 and 45
              and period_of_report between '2014-03-31' and '2019-09-30'
              and (knowledge_estimated or (accepted_at at time zone 'America/New_York')::date<=filing_date)
        """)
        db.execute("""
            create temp table reports as
            with cohort as (
              select manager,row_number() over(order by table_entry_total desc,manager) as rank_id
              from originals where quarter_end='2014-03-31'
              order by rank_id limit 64
            )
            select *, (rank_id-1)//8 as batch from originals join cohort using(manager)
        """)
        db.sql("select * from reports order by manager,quarter_end").write_parquet(str(out/"reports.parquet"))
        db.read_parquet(str(source/"*-holdings.parquet")).create_view("h")
        db.sql("""
            select r.*,h.cusip,upper(trim(issuer_name)) issuer,
              case when upper(trim(title_of_class)) in ('COMMON STOCK','COMMON') then 'COM'
                   else upper(trim(title_of_class)) end share_class,
              shares_or_principal::bigint shares, value_usd
            from h join reports r on h.manager_cik=r.manager and h.accession_number=r.filing_13f
              and h.period_of_report=r.quarter_end
            where h.shares_or_principal_type='SH' and h.put_call is null
              and investment_discretion='SOLE' and other_managers is null and not value_flagged
              and h.value_reported_units='thousands' and h.value_usd>0
              and h.shares_or_principal>0 and floor(h.shares_or_principal)=h.shares_or_principal
              and regexp_full_match(cusip,'[0-9A-Z]{9}')
              and upper(trim(title_of_class)) in ('COM','COMMON','COMMON STOCK','COM NEW',
                    'CL A','CL B','COM CL A','COM CL B')
            order by r.manager,r.quarter_end,h.cusip
        """).write_parquet(str(out/"positions.parquet"),compression="zstd")
        db.read_parquet(str(out/"positions.parquet")).create_view("p")
        facts = db.sql("""select count(*) as reports, count(distinct manager) as managers,
                     count(*) filter(where knowledge_estimated) as date_only,
                     count(*) filter(where original_expires is not null) as amendments
                     from reports""").df().to_dict("records")[0]
        if facts["managers"]!=64:
            raise ValueError("too few original managers")
        return dict(**facts, positions=db.table("p").count("*").fetchone()[0])


def match(root, out, batch):
    x = pd.read_parquet(root/"managers/positions.parquet", filters=[("batch","=",batch)])
    for field in ("reported","quarter_end","original_expires"):
        x[field] = pd.to_datetime(x[field])
    x["accepted"] = x.reported
    with connect() as db:
        db.read_parquet(str(root/"archive/filings.parquet")).create_view("filings")
        ids = db.sql("""
            select ticker, cik, name, period, greatest(accepted::date,filed) available_after,
                   ticker || ':' || cik as security_id, filed as start_date, null::date end_date,
                   count(*) over(partition by accession)>1 as collision
            from filings where form='10-K' and period<=filed and accepted>=period
              and regexp_full_match(cik,'[0-9]{10}')
        """).df()
    results = []
    for _,g in x.groupby("manager"):
        results.append(link(g,ids,root/"market/marks.parquet"))
    if not results:
        raise ValueError("empty batch")
    linked = pd.concat(results, ignore_index=True).sort_values(["manager","quarter_end","cusip"])
    linked.to_parquet(out/"links.parquet",index=False)
    return dict(positions=len(x),managers=x.manager.nunique(),matches=len(linked),
                issuers=linked.cik.nunique(),usable_changes=int(linked.share_delta_pct.notna().sum()))
