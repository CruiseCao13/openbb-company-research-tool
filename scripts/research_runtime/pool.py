"""A separate fixed-rank cohort using the pinned disclosures and formation policy."""
import json
import pandas as pd

import breadth
import broader
import origins
from panel import connect
from capture import acquire


class Paths:
    def __init__(self, root, routes):
        self.root = root
        self.routes = routes

    def __truediv__(self, part):
        return self.root/self.routes.get(part,part)


def prepare(root,raw,out):
    folder = raw/"holdings"
    years = range(2014,2020)
    for year in years:
        acquire(folder,year)
    with connect() as db:
        for suffix in ("filings","holdings"):
            db.read_parquet([str(folder/f"{y}-{suffix}.parquet") for y in years]).create_view(suffix)
        for label, filename in (("m","master/master"),("initial","market/positions"),
                                ("prior","managers/reports")):
            db.read_parquet(str(root/(filename+".parquet"))).create_view(label)
        db.execute("""
            create temp table dated as
            with normalized as (
                select *, count(*) filter(where form_type='13F-HR' and not is_amendment) over w n,
                  min(filing_date) filter(where form_type='13F-HR/A') over w original_expires
                from filings window w as (partition by manager_cik,period_of_report)
            )
            select manager_cik manager, period_of_report quarter_end, accession_number filing_13f,
                   filing_date reported, table_entry_total, knowledge_estimated, original_expires
            from normalized f
            semi join m on m.accession=f.accession_number and m.form=f.form_type
                and m.filed=f.filing_date and m.cik=f.manager_cik
            anti join initial i on i.manager=f.manager_cik
            where n=1 and form_type='13F-HR' and not is_amendment
              and report_type='13F HOLDINGS REPORT' and other_included_managers_count=0
              and not is_confidential_omitted and value_reported_units='thousands'
              and value_quality='ok' and control_totals_match and table_entry_total=rows_parsed
              and filing_date-period_of_report between 1 and 45
              and period_of_report between '2014-03-31' and '2019-09-30'
              and (knowledge_estimated or (accepted_at at time zone 'America/New_York')::date<=filing_date)
        """)
        db.execute("""
            create temp table ranks as select manager,
              row_number() over(order by table_entry_total desc,manager) rank_id
            from dated where quarter_end='2014-03-31'
        """)
        if db.sql("""select count(*) from ranks semi join prior using(manager,rank_id)
                     where rank_id<=64""").fetchone()[0]!=64:
            raise ValueError("manager ranking drift")
        db.execute("""
            create temp table eligible as select *, (rank_id-65)//16 as batch
              from dated join ranks using(manager) where rank_id between 65 and 512
        """)
        if (db.sql("select count(distinct manager) from eligible").fetchone()[0]!=448 or
                db.sql("select count(*) from eligible semi join prior using(manager)").fetchone()[0]):
            raise ValueError("incomplete or overlapping roster")
        db.sql("select * from eligible order by manager,quarter_end").write_parquet(str(out/"reports.parquet"))
        db.sql("""
            with h as (
              select *,upper(trim(title_of_class)) as label from holdings
              where shares_or_principal_type='SH' and put_call is null and other_managers is null
                and investment_discretion='SOLE' and not value_flagged and value_reported_units='thousands'
                and value_usd>0 and isfinite(value_usd) and shares_or_principal>0
                and floor(shares_or_principal)=shares_or_principal and isfinite(shares_or_principal)
                and regexp_full_match(cusip,'[0-9A-Z]{9}')
            )
            select e.*,h.cusip,upper(trim(h.issuer_name)) issuer,
                   case when label in ('COMMON','COMMON STOCK') then 'COM' else label end share_class,
                   shares_or_principal::bigint shares,value_usd
              from eligible e join h on e.manager=h.manager_cik and e.filing_13f=h.accession_number
                    and e.quarter_end=h.period_of_report
              where label in ('COM','COMMON','COMMON STOCK','COM NEW','CL A','CL B','COM CL A','COM CL B')
            order by batch,manager,quarter_end,cusip
        """).write_parquet(str(out/"positions.parquet"),compression="zstd")
        db.read_parquet(str(out/"positions.parquet")).create_view("p")
        groups = [row[0] for row in db.sql("select distinct batch from p order by batch").fetchall()]
        return dict(roster=448,batches=groups,positions=db.table("p").count("*").fetchone()[0],
                    managers=db.sql("select count(distinct manager) from p").fetchone()[0],
                    filings=db.table("eligible").count("*").fetchone()[0],action="NO_ACTION")


def match(root,out,batch):
    paths = Paths(root,{"managers/positions.parquet":"pool/positions.parquet"})
    return breadth.match(paths,out,batch)


def combine(root,out):
    plan = json.loads((root/"pool/result.json").read_text())
    folders = [root/f"pool_group_{i:02d}" for i in plan["batches"]]
    receipts = [json.loads((f/"result.json").read_text()) for f in folders]
    for field in ("positions","managers"):
        if sum(r[field] for r in receipts)!=plan[field]:
            raise ValueError("partial roster")
    with connect() as db:
        db.read_parquet([str(f/"links.parquet") for f in folders]).create_view("x")
        if db.sql("select 1 from x group by manager,quarter_end,cusip having count(*)>1 limit 1").fetchone():
            raise ValueError("repeated mark")
        db.sql("select * from x order by manager,quarter_end,cusip").write_parquet(
            str(out/"links.parquet"),compression="zstd")
        for name in ("cover.parquet","sectors.parquet"):
            (out/name).hardlink_to(root/"market"/name)
        return db.sql("""select count(*) accepted_marks,count(distinct cik) issuers,
            count(distinct manager) managers from x""").df().to_dict("records")[0]


def identify(root,out):
    stats = origins.identify(Paths(root,{"market":"pool_links"}),out)
    path = out/"candidates.parquet"
    prior = pd.concat([pd.read_parquet(root/k/"candidates.parquet",columns=["cik","day"])
                       for k in ("candidates","additional_candidates")],ignore_index=True)
    fields = ["manager","ticker","cik","cusip","share_class","quarter_end","reported","original_expires"]
    marks = pd.read_parquet(root/"pool_links/links.parquet",columns=fields)
    new, old, expired = broader.new_rows(pd.read_parquet(path),prior,marks)
    path.rename(out/"screened.parquet")
    new.to_parquet(path,index=False)
    return dict(screened=stats["eligible"],previous=old,expired=expired,added=len(new),
                issuers=new.cik.nunique(),dates=new.day.nunique())


def prices(root,raw,out):
    with connect() as db:
        db.read_parquet(str(root/"market/bars.parquet")).create_view("first_release")
        db.read_parquet(str(root/"extra_prices/bars.parquet")).create_view("second_release")
        db.sql("""select * from first_release union all by name
            select * from second_release anti join first_release using(ticker)""").write_parquet(
                str(out/"cache.parquet"),compression="zstd")
    paths = Paths(root,{"market/bars.parquet":out/"cache.parquet",
                        "additional_candidates/candidates.parquet":"pool_candidates/candidates.parquet"})
    result = broader.prices(paths,raw,out)
    (out/"cache.parquet").unlink()
    return result


def form(root,out,year):
    paths = Paths(root,{"market/bars.parquet":"pool_prices/bars.parquet"})
    return origins.lock_year(paths,root/"pool_candidates",out,year)
