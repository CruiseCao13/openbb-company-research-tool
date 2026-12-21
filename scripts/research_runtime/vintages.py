"""Corroborate filing sessions. Mirrored extracts never confer primary status."""
import io
import json
import zipfile

import pandas as pd
from panel import connect,session_index
from primary import validate_detail
from research.panel.checks import digest

PINS = {
    "2017q1.json.capture":"aa134184fbc2b520e92330b57a97eaf27f5b064a1d92782b0f9ad40aeec16336",
    "submissions.csv.capture":"d1ad1a00d7afea48b42cc841763586b2b6688bdcb7e19eec84b05ec73a09c097",
    "detail.json":"2f74bb34c8fc093cdf22bee9f59d81a7ed91041eb410000c9db8a99196605a5d"
}


def submissions(path):
    # The archive is a JSON object of escaped TSV strings. Only decode sub.txt.
    marker = b'"sub.txt":'
    with zipfile.ZipFile(path) as z:
        if z.namelist()!=["2017q1.json"] or z.infolist()[0].file_size>600_000_000:
            raise ValueError("unexpected FSDS member")
        with z.open("2017q1.json") as f:
            tail = b""
            while block:=f.read(512*1024):
                buf = tail+block
                if marker in buf:
                    raw = buf.split(marker,1)[1]+f.read(16_000_000)
                    text,_ = json.JSONDecoder().raw_decode(raw.decode(errors="strict").lstrip())
                    x = pd.read_csv(io.StringIO(text),sep="\t",dtype=str,quoting=3,
                                    usecols=["adsh","cik","form","period","filed","accepted"])
                    x = x.loc[x.form.eq("10-K")].copy()
                    x["cik"] = x.cik.str.zfill(10)
                    x["filed"] = pd.to_datetime(x.filed,format="%Y%m%d")
                    x["period"] = pd.to_datetime(x.period,format="%Y%m%d")
                    x["old_time"] = pd.to_datetime(x.accepted,format="mixed")
                    return x.rename(columns={"adsh":"accession"}).drop(columns=["accepted","form"])
                tail = buf[-len(marker):]
    raise ValueError("missing submission table")


def timing(x,idx):
    # Never interpret minute-resolution timestamps as verified seconds.
    valid = x.comparison.notna()
    cutoff = x[["filed","comparison"]].max(axis=1).dt.normalize()
    slots = idx.searchsorted(cutoff,side="right")
    x["next_session"] = idx.append(pd.DatetimeIndex([pd.NaT])).take(slots)
    x.loc[~valid,"next_session"] = pd.NaT
    x["result"] = "missing"
    x.loc[valid,"result"] = "same_session_different_minute"
    agree = x.comparison.dt.floor("min")==x.accepted.dt.floor("min")
    x.loc[valid & agree,"result"] = "same_minute"
    x.loc[valid & x.next_session.ne(x.available_from),"result"] = "session_disagreement"
    return x


def audit(root,raw,out):
    folder = raw/"statement-checks"
    for name,pin in PINS.items():
        if digest(folder/name)!=pin:
            raise ValueError("unreviewed submission archive")
    d = json.loads((folder/"detail.json").read_text())
    validate_detail(d)
    legacy = submissions(folder/"2017q1.json.capture")
    with connect() as db:
        db.read_csv(str(folder/"submissions.csv.capture"),all_varchar=True).create_view("mirror")
        db.read_parquet(str(root/"fundamentals/drivers.parquet")).create_view("drivers")
        x = db.sql("""
        with dates as (
          select lpad(cik,10,'0') cik,lpad(adsh,18,'0') id,
                 try_cast(period as date) period,try_cast(accepted as timestamp) comparison
          from mirror where form='10-K' and regexp_full_match(cik,'[0-9]{1,10}')
             and regexp_full_match(adsh,'[0-9]{1,18}')
          qualify count(*) over(partition by id)=1
        )
        select a.cik,a.accession,a.filed,a.fiscal_end as period,a.accepted,a.available_from,b.comparison
          from drivers a left join dates b on a.cik=b.cik and replace(a.accession,'-','')=b.id
            and a.fiscal_end=b.period order by a.cik,a.filed
        """).df()
    x = timing(x,session_index()).merge(legacy,on=["cik","accession","filed","period"],
                                       how="left",validate="one_to_one")
    old = x.old_time.notna()
    x.to_parquet(out/"comparisons.parquet",index=False)
    a = pd.read_parquet(root/"annual_review/windows.parquet")
    b = pd.read_parquet(root/"pool_review/annual.parquet").rename(columns={"status":"kind"})
    columns = ["cik","accession","day","kind"]
    y = pd.concat([a[columns],b[columns]],ignore_index=True).merge(
        x,on=["cik","accession"],how="left",validate="many_to_one")
    where = y.cik.eq(d["cik"]) & y.accession.eq(d["accession"])
    if (not where.any() or not y.loc[where,"period"].eq(pd.Timestamp(d["period"])).all()
            or not y.loc[where,"filed"].eq(pd.Timestamp(d["filed"])).all()
            or not y.loc[where,"accepted"].eq(pd.Timestamp(d["accepted"])).all()
            or y.accepted.isna().any() or y.duplicated(["cik","day"]).any()):
        raise ValueError("unmatched annual document")
    y.loc[where,"kind"] = "exact"
    y["primary_missing"] = y.kind.isin(["missing","missing_primary"])
    y.to_parquet(out/"coverage.parquet",index=False)
    pending = y[y.primary_missing]
    return dict(reports=len(x),sessions=x.result.value_counts().to_dict(),
                legacy_matches=int(old.sum()),legacy_equal_minutes=int((
                    x.old_time.dt.floor("min")==x.accepted.dt.floor("min")).sum()),
                sealed_windows=len(y),originals=y.accession.nunique(),
                missing_windows=len(pending),missing_originals=pending.accession.nunique(),
                missing_with_two_mirrors=int((pending.old_time.notna() &
                   pending.old_time.eq(pending.comparison) & pending.result.eq("same_minute")).sum()),
                sealed_sessions=y.result.value_counts().to_dict(),overwritten=0,action="NO_ACTION")
