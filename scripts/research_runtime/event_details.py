"""Complete item lists where SEC evidence permits. Keep reused control dates explicit."""
import json
from pathlib import Path
import subprocess
import sys
import pandas as pd
from panel import connect
from primary import validate_detail
from research.panel.checks import digest

PIN = "1fc0e395742574f42273b024d9238e0848781d648795c137d7047377495a4a67"


def verdict(rows,found):
    if not rows:
        raise ValueError("no linked filing for unresolved event")
    if any("2.02" in found.get(k,()) for k in rows):
        return "results_item"
    return "other_8k" if all(k in found for k in rows) else "unknown_item"


def review(root,raw,out):
    source = raw/"statement-checks/items.json"
    if digest(source)!=PIN:
        raise ValueError("changed item review")
    refs = json.loads(source.read_text())
    found = {(*validate_detail(row),row["filed"]):row["items"] for row in refs}
    if len(found)!=len(refs) or not all(found.values()):
        raise ValueError("ambiguous source")
    x = pd.read_parquet(root/"breach_dates/events.parquet").reset_index(drop=True)
    with connect() as db:
        db.register("slots",x.rename_axis("slot").reset_index())
        db.read_parquet(str(root/"master/master.parquet")).create_view("m")
        matched = db.sql("""
            select distinct slot,s.cik,m.accession,m.filed from slots s join m using(cik)
            where s.label='unknown_item' and m.form='8-K' and abs(date_diff('day',anchor,m.filed))<=1
        """).df()
    matched["key"] = [(r.cik,r.accession,str(r.filed.date())) for r in matched.itertuples()]
    if not set(found)<=set(matched.key):
        raise ValueError("primary document outside risk sets")
    for i in x.index[x.label=="unknown_item"]:
        x.at[i,"label"] = verdict(matched.loc[matched.slot==i,"key"].tolist(),found)
    x.to_parquet(out/"reviewed.parquet",index=False)
    pairs = x[x.matched].copy()
    pairs[["pair","breach","label"]].to_csv(out/"slots.csv",index=False)
    p = pairs.assign(hit=pairs.label.eq("results_item"),unknown=pairs.label.eq("unknown_item"))
    rate = p[p.breach].set_index("pair")[["hit","unknown"]].astype(float)
    control = p[~p.breach].groupby("pair")[["hit","unknown"]].mean()
    if not rate.index.is_unique or set(rate.index)!=set(control.index):
        raise ValueError("incomplete risk sets")
    low = (rate.hit-control.hit-control.unknown).mean()
    high = (rate.hit+rate.unknown-control.hit).mean()
    exe = Path(sys.executable).with_name("Rscript")
    r = subprocess.check_output([exe if exe.exists() else "Rscript","--vanilla",
        Path(__file__).with_name("item_bounds.R"),out/"slots.csv"],text=True,timeout=90)
    ref = list(map(float,r.split()))
    if len(ref)!=2 or not all(abs(u-v)<1e-10 for u,v in zip(ref,[low,high])):
        raise ValueError("bounds disagree")
    return dict(sets=len(rate),checked_documents=len(found),unknown_documents=matched.key.nunique()-len(found),
        breaches=p[p.breach].label.value_counts().to_dict(),controls=p[~p.breach].label.value_counts().to_dict(),
        disclosure_difference_bounds=[low,high],r_check="VERIFIED",causal_claim=False,action="NO_ACTION")
