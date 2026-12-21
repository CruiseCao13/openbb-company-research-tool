"""Post-seal clock, class and independent arithmetic checks for the extension."""
from pathlib import Path
import json
import subprocess
import sys

import pandas as pd
from panel import connect, session_index
from primary import DETAILS, inspection, first_session, classify, validate_detail
from research.panel.checks import digest
from broader import Release
from extension import PINS
import score

EXTRA_DIGEST = "a946ad54b33c09dfd2eca703738aef9791e91845ebbe61ac442ec5bb2c036c01"


def read_extra(root):
    previous = score.LOCK
    try:
        score.LOCK = PINS
        return score.read_seals(Release(root))
    finally:
        score.LOCK = previous


def clock_check(root, raw, out):
    evidence = {}
    for file, pin in [("inspected",DETAILS),("additional",EXTRA_DIGEST)]:
        path = raw/f"filing-details/{file}.json"
        if digest(path)!=pin:
            raise ValueError("damaged filing reference")
        for row in json.loads(path.read_text())["records"]:
            if row["form"]!="10-K":
                continue
            check = dict(row)
            if check["url"].endswith("-index.html"):
                check["url"] = check["url"][:-1]
            key = validate_detail(check)
            if key in evidence:
                raise ValueError("duplicate annual reference")
            evidence[key]=row
    idx = session_index()
    rows = []
    for s in read_extra(root):
        c,x = s["case"],s["estimate"]
        ref = evidence.get((c["cik"],c["accession"]))
        status = "missing_primary"
        shift = None
        if ref:
            if ref["period"]!=x["fiscal_end"][:10] or ref["filed"]!=x["filed"][:10]:
                raise ValueError("report date changed")
            actual = first_session(idx,ref["filed"],ref["accepted"])
            shift = int((pd.Timestamp(ref["accepted"])-pd.Timestamp(x["accepted"])).total_seconds())
            status = "same_clock" if shift==0 else "wall_clock_conflict"
            if actual!=pd.Timestamp(x["available_from"]) or actual>pd.Timestamp(c["observed_on"]):
                status = "changed_eligibility"
        rows.append(dict(cik=c["cik"],accession=c["accession"],day=c["observed_on"],
                         end_day=c["horizon_end"],status=status,shift=shift,
                         reference_days=s["record"]["evidence"]["reference_return_days"]))
    table = pd.DataFrame(rows)
    table.to_parquet(out/"annual.parquet",index=False)
    with connect() as db:
        db.register("formed",table)
        db.read_parquet(str(root/"additional_candidates/candidates.parquet")).create_view("c")
        db.read_parquet(str(root/"master/master.parquet")).create_view("m")
        flagged = db.sql("""
            select distinct f.cik,f.day,f.end_day,c.share_class,m.form,m.accession,m.filed,
                m.filed>=f.day::date as in_window
            from formed f join c on c.cik=f.cik and c.day=f.day::date
            join m on m.cik=f.cik and m.form in ('25','25-NSE')
                    and m.filed between f.day::date-interval 1 year and f.end_day::date
            order by f.cik,f.day,m.accession
        """).df()
    known = {r["accession"]:r for r in inspection()["notices"]}
    flagged["class_review"] = [
        classify(known[r["accession"]],r) if r["accession"] in known and
        str(r["filed"].date())==known[r["accession"]]["filed"] else "unresolved"
        for r in flagged.to_dict("records")]
    flagged.to_parquet(out/"alerts.parquet",index=False)
    unresolved = flagged[flagged.class_review=="unresolved"]
    return dict(windows=len(table),unique_originals=table.accession.nunique(),
        clocks=table.status.value_counts().to_dict(),offset_seconds=table["shift"].dropna().astype(int).value_counts().to_dict(),
        reference_days=table.reference_days.value_counts().to_dict(),distinct_union_primary=len(evidence),
        notice_windows=len(flagged.drop_duplicates(["cik","day"])),unknown_windows=len(unresolved.drop_duplicates(["cik","day"])),
        unknown_notices=unresolved.accession.nunique(),unknown_during_window=int(unresolved.in_window.sum()),
        strict_admissions=0,action="NO_ACTION")


def verify(root, out):
    release = read_extra(root)
    days = pd.read_parquet(root/"extended_score/paths.parquet")
    days.to_csv(out/"paths.csv",index=False)
    rows = []
    for n,s in enumerate(release):
        case,rec = s["case"],s["record"]
        for key,returns in case["daily_returns"].items():
            rows.extend(dict(group=f"{n}-{key}",ret=v,
                         es=rec["current_review"]["daily_asset_es"][key]) for v in returns)
    pd.DataFrame(rows).to_csv(out/"risk.csv",index=False)
    pd.DataFrame([s["estimate"] for s in release]).to_csv(out/"estimates.csv",index=False)
    scored = pd.read_parquet(root/"extended_score/scored.parquet")
    scored.to_csv(out/"outcomes.csv",index=False)
    binary = Path(sys.executable).with_name("Rscript")
    reply = subprocess.check_output([binary if binary.exists() else "Rscript","--vanilla",
             Path(__file__).with_name("extension.R"),out,root/"extended_score/actions.csv",
             root/"notice_scope/entitlements.csv"],text=True,timeout=240)
    check = dict(line.split("=",1) for line in reply.splitlines() if "=" in line)
    expected = json.loads((root/"extended_score/result.json").read_text())
    for k in ("actions","missed_holds","observed","stock_brier"):
        if not abs(float(check[k])-expected[k])<1e-10:
            raise ArithmeticError(k)
    if check["status"]!="VERIFIED":
        raise ValueError("R review incomplete")
    return check
