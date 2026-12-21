"""Inspect dependencies in manager votes and check the frozen annual clocks."""
from zoneinfo import ZoneInfo
import json
import pandas as pd

from panel import connect
from primary import DETAILS
from confirm import EXTRA_DIGEST
from research.panel.checks import digest


def classify_clock(accepted, shift):
    if pd.isna(accepted):
        return "missing"
    if shift == 0:
        return "exact"
    offset = pd.Timestamp(accepted).tz_localize(ZoneInfo("America/New_York")).utcoffset()
    return "offset_compatible" if shift == -offset.total_seconds() else "other"


def collapse(p):
    keys = ["q","cik","cusip","shares","value_usd"]
    if p.duplicated(["q","cik","manager_cik"]).any():
        raise ValueError("ambiguous vote")
    v = p.drop_duplicates(keys).groupby(["q","cik"]).match.agg(["size","sum"])
    v["reject"] = (v["size"]>=3) & (2*v["sum"]<v["size"])
    v["support"] = (v["size"]>=3) & (2*v["sum"]>v["size"])
    return v


def marks(root,out):
    quarters = json.loads((root/"withheld/result.json").read_text())["quarters"]
    folders = [root/("comparison_"+q) for q in quarters]
    p = pd.concat([pd.read_parquet(f/"detail.parquet") for f in folders],ignore_index=True)
    old = pd.concat([pd.read_parquet(f/"summary.parquet") for f in folders],ignore_index=True)
    x = old.join(collapse(p),on=["q","cik"],rsuffix="_distinct",validate="one_to_one")
    x.to_parquet(out/"sensitivity.parquet",index=False)
    cited = pd.concat([pd.read_parquet(root/k/"scored.parquet",columns=["cik"])
                       for k in ("score","extended_score")])
    rejected = x[x.status=="reject"]
    return dict(reports=len(p),distinct_positions=int(x.size_distinct.sum()),
                prior_rejects=len(rejected), persistent_rejects=int(rejected.reject.eq(True).sum()),
                prior_support=int(x.status.eq("support").sum()),
                persistent_support=int((x.status.eq("support") & x.support.eq(True)).sum()),
                scored_windows_for_rejected_issuers=int(cited.cik.isin(rejected.cik).sum()),
                independent_certifications=0,released=0,action="NO_ACTION")


def timing(root,raw,out):
    references = []
    for stem,pin in [("inspected",DETAILS),("additional",EXTRA_DIGEST)]:
        path = raw/f"filing-details/{stem}.json"
        if digest(path)!=pin:
            raise ValueError("changed clock reference")
        references.extend(row for row in json.loads(path.read_text())["records"] if row["form"]=="10-K")
    a = pd.read_parquet(root/"primary_clocks/timing.parquet").rename(
        columns={"observed":"day","shift_seconds":"shift"})
    b = pd.read_parquet(root/"extended_review/annual.parquet")
    cols = ["cik","accession","day","shift"]
    x = pd.concat([a[cols],b[cols]],ignore_index=True).merge(
        pd.DataFrame(references)[["cik","accession","accepted","filed"]],
        on=["cik","accession"],how="left",validate="many_to_one")
    if x.duplicated(["cik","day"]).any() or not x.accepted.isna().equals(x["shift"].isna()):
        raise ValueError("cannot reconcile clock coverage")
    x["kind"] = [classify_clock(t,d) for t,d in zip(x.accepted,x["shift"])]
    with connect() as db:
        db.register("sealed",x)
        db.read_parquet(str(root/"master/master.parquet")).create_view("m")
        db.read_parquet(str(root/"archive/filings.parquet")).create_view("f")
        db.read_parquet(str(root/"fundamentals/drivers.parquet")).create_view("d")
        # Same issuer alone is only a warning. A missing period never proves a revision.
        amendments = db.sql("""
            select distinct s.cik,s.accession,s.day,m.accession as amendment,m.filed as released,
                   f.period as amended_period,d.fiscal_end,d.censor_from,
                   case when f.period is null then 'unmapped'
                        when f.period=d.fiscal_end then 'same_period' else 'other_period' end kind
            from sealed s join d using(cik,accession)
              join m on m.cik=s.cik and m.form='10-K/A'
                and m.filed between d.filed and s.day::date
              left join f on f.cik=m.cik and f.accession=m.accession and f.filed=m.filed
                   and f.form=m.form
            order by s.cik,s.day,m.accession
        """).df()
        missing = db.sql("""select count(*) from sealed s
            anti join d using(cik,accession)""").fetchone()[0]
    if missing:
        raise ValueError("missing original annual record")
    x.to_parquet(out/"windows.parquet",index=False)
    amendments.to_parquet(out/"revisions.parquet",index=False)
    return dict(windows=len(x),originals=x.accession.nunique(),
                clocks=x.kind.value_counts().to_dict(),
                original_clocks=x.drop_duplicates(["cik","accession"]).kind.value_counts().to_dict(),
                amendments=amendments.kind.value_counts().to_dict(),
                flagged_windows=len(amendments.drop_duplicates(["cik","day"])),
                adjusted_clocks=0,action="NO_ACTION")
