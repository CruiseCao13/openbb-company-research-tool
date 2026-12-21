"""Post-score position-to-price checks on managers withheld from formation."""
from pathlib import Path
import json
import subprocess
import sys

import pandas as pd
from capture import acquire
from panel import connect


def extract(root,raw,out):
    source = raw/"holdings"
    for y in range(2014,2020):
        acquire(source,y)
    with connect() as db:
        for key,name in (("c1","candidates/candidates"),("c2","additional_candidates/candidates"),
                         ("prior","market/positions"),("roster","managers/reports"),
                         ("master","master/master"),("marks","market/marks")):
            db.read_parquet(str(root/(name+".parquet"))).create_view(key)
        db.read_parquet(str(source/"*-filings.parquet")).create_view("reports")
        db.read_parquet(str(source/"*-holdings.parquet")).create_view("h")
        # Use the actual quarter associated with each dated filing, never a current symbol map.
        db.execute("""
            create temp table targets as
            with population as (
              select distinct cik,cusip,ticker,share_class,filing_13f from c1
              union select distinct cik,cusip,ticker,share_class,filing_13f from c2
            ), spell as (
              select distinct p.cik,p.cusip,p.ticker,p.share_class,r.period_of_report as q
              from population p join reports r on p.filing_13f=r.accession_number
              where r.form_type='13F-HR' and r.period_of_report between '2014-03-31' and '2019-09-30'
            ), single_map as (
              select * from spell qualify count(*) over(partition by q,cik)=1
                    and count(*) over(partition by q,cusip)=1
                    and count(*) over(partition by q,ticker)=1
            )
            select s.*,m.date as price_date,m.close
            from single_map s join marks m on s.ticker=m.ticker and s.q>=m.date
              and s.q-m.date::date between 0 and 5 and m.close>0
            qualify count(*) over(partition by q,cusip)=1
        """)
        db.sql("select * from targets order by q,cusip").write_parquet(str(out/"targets.parquet"))
        db.execute("""
            create temp table eligible as
            with disallow as (select manager from roster union select manager from prior),
            singleton as (
             select *,count(*) over(partition by manager_cik,period_of_report) n
             from reports where form_type in ('13F-HR','13F-HR/A')
            )
            select accession_number,manager_cik,period_of_report,filing_date
              from singleton s anti join disallow d on d.manager=s.manager_cik
              semi join master m on m.cik=s.manager_cik and m.accession=s.accession_number
                   and m.filed=s.filing_date and m.form=s.form_type
              where n=1 and form_type='13F-HR' and not is_amendment
                and filing_date-period_of_report between 1 and 45
                and control_totals_match and table_entry_total=rows_parsed
                and not is_confidential_omitted and value_reported_units='thousands'
                and other_included_managers_count=0 and report_type='13F HOLDINGS REPORT'
        """)
        db.sql("""
            with positions as (
              select t.q,t.cik,t.cusip,t.ticker,t.close,h.manager_cik,h.accession_number,
                     h.shares_or_principal shares,h.value_usd,t.share_class,
                     case when upper(trim(h.title_of_class)) in ('COMMON','COMMON STOCK')
                          then 'COM' else upper(trim(h.title_of_class)) end as class_key
                from h join eligible e using(accession_number,manager_cik,period_of_report)
                  join targets t on t.cusip=h.cusip and t.q=h.period_of_report
                where h.shares_or_principal_type='SH' and h.put_call is null
                  and h.investment_discretion='SOLE' and h.other_managers is null
                  and h.value_reported_units='thousands'
                  and h.shares_or_principal>0 and floor(h.shares_or_principal)=h.shares_or_principal
                  and h.value_usd>0 and isfinite(h.value_usd) and isfinite(h.shares_or_principal)
                qualify count(*) over(partition by t.q,t.cusip,h.manager_cik)=1
            )
            select * from positions where class_key=share_class order by q,cusip,manager_cik
        """).write_parquet(str(out/"positions.parquet"),compression="zstd")
        db.read_parquet(str(out/"positions.parquet")).create_view("p")
        result = db.sql("""select count(*) as positions,count(distinct manager_cik) as managers,
                              count(distinct cik) as issuers from p""").df().to_dict("records")[0]
        quarters = [x[0].isoformat() for x in db.sql("select distinct q from targets order by q").fetchall()]
        if not quarters or not result["positions"]:
            raise ValueError("no external marks")
        return dict(**result,targets=db.table("targets").count("*").fetchone()[0],quarters=quarters)


def quarter(root,out,day):
    d = pd.Timestamp(day).date()
    p = pd.read_parquet(root/"withheld/positions.parquet",filters=[("q","=",d)])
    t = pd.read_parquet(root/"withheld/targets.parquet",filters=[("q","=",d)])
    if t.empty or p.duplicated(["cik","manager_cik"]).any():
        raise ValueError("missing target or ambiguous manager")
    p["match"] = abs(p.value_usd-p.close*p.shares)<=500+(.005+1e-10)*p.shares
    p.to_parquet(out/"detail.parquet",index=False)
    votes = p.groupby("cik").match.agg(["size","sum"])
    x = t.join(votes,on="cik").fillna({"sum":0,"size":0})
    x["status"] = "insufficient"
    enough = x["size"]>=3
    for op,k in [(2*x["sum"]>x["size"],"support"),(2*x["sum"]<x["size"],"reject"),
                 (2*x["sum"]==x["size"],"tie")]:
        x.loc[enough & op,"status"] = k
    x.to_parquet(out/"summary.parquet",index=False)
    return dict(quarter=day,targets=len(t),checks=len(p),matches=int(p.match.sum()),
                verdicts=x.status.value_counts().to_dict(),independent_certifications=0)


def combine(root,out):
    r = json.loads((root/"withheld/result.json").read_text())
    folders = [root/("comparison_"+x) for x in r["quarters"]]
    p = pd.concat([pd.read_parquet(x/"detail.parquet") for x in folders],ignore_index=True)
    v = pd.concat([pd.read_parquet(x/"summary.parquet") for x in folders],ignore_index=True)
    if (len(p)!=r["positions"] or len(v)!=r["targets"] or v.duplicated(["q","cik"]).any()
            or p.duplicated(["q","cik","manager_cik"]).any()):
        raise ValueError("incomplete partitions")
    p[["q","cik","value_usd","shares","close"]].to_csv(out/"positions.csv",index=False)
    v[["q","cik","status"]].to_csv(out/"results.csv",index=False)
    binary = Path(sys.executable).with_name("Rscript")
    reply = subprocess.check_output([binary if binary.exists() else "Rscript","--vanilla",
        Path(__file__).with_name("marks.R"),out],text=True,timeout=240)
    if int(reply.strip())!=int(p.match.sum()):
        raise ValueError("position-to-price mismatch")
    return dict(issuers=p.cik.nunique(),managers=p.manager_cik.nunique(),quarters=len(folders),
                comparisons=len(p),matches=int(p.match.sum()),targets=len(v),
                verdicts=v.status.value_counts().to_dict(),r_check="VERIFIED",
                independent_certifications=0,action="NO_ACTION")
