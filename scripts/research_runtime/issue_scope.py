"""Apply reviewed exchange security classes only to the exact public notices."""
import json
from pathlib import PurePosixPath
from urllib.parse import urlsplit
import re

import pandas as pd
from research.panel.checks import digest

PIN = "5cf623fd6d4e8086936f96d605aa9868106cac74d680958ed3ae2d7e2cf3362c"
NONCOMMON = {"Guarantor of the 3.25% Notes Due 2019",
             "5.75% Junior Subordinated Debentures due 2052","Corporate Units"}


def key(r):
    u = urlsplit(r["source"])
    path = PurePosixPath(u.path)
    folder = path.parent.name
    if (u.scheme!="https" or u.netloc!="www.sec.gov" or u.query or u.fragment
            or r["exchange"]!="0000876661" or not re.fullmatch(r"[0-9]{10}",r["issuer"])
            or not re.fullmatch(r"0000876661[0-9]{8}",folder)
            or u.path not in {f"/Archives/edgar/data/{int(cik)}/{folder}/primary_doc.xml"
                              for cik in [r["exchange"],r["issuer"]]}
            or r["signed"][2:4]!=folder[10:12]):
        raise ValueError("invalid exchange source")
    return f"{folder[:10]}-{folder[10:12]}-{folder[12:]}"


def lookup(raw):
    path = raw/"filing-details/classes.json"
    if digest(path)!=PIN:
        raise ValueError("different exchange class extract")
    docs = json.loads(path.read_text())
    by_id = {key(d):d for d in docs}
    if len(by_id)!=len(docs):
        raise ValueError("duplicate exchange review")
    return by_id


def assess(row, docs):
    record = docs.get(row["accession"])
    if (row["form"]=="25-NSE" and row["share_class"]=="COM" and record
            and row["cik"]==record["issuer"] and str(pd.Timestamp(row["filed"]).date())==record["signed"]
            and record["instrument"] in NONCOMMON):
        return "other_instrument"
    return "unresolved"


def review(root,raw,out):
    docs = lookup(raw)
    alerts = pd.read_parquet(root/"extended_review/alerts.parquet")
    pending = alerts[alerts.class_review=="unresolved"].copy()
    if set(docs)!=set(pending.accession):
        raise ValueError("notice population changed")
    pending["review"] = [assess(r,docs) for r in pending.to_dict("records")]
    pending["instrument"] = pending.accession.map(lambda a:docs[a]["instrument"])
    pending.to_parquet(out/"review.parquet",index=False)
    unknown = pending[pending.review=="unresolved"]
    return dict(notices=len(docs),windows=len(pending.drop_duplicates(["cik","day"])),
                other_class=int(pending.review.eq("other_instrument").sum()),
                still_unresolved=len(unknown),in_horizon_unresolved=int(unknown.in_window.sum()),
                authenticated_exit_returns=0,action="NO_ACTION")
