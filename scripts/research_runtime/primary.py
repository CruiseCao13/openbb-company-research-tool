"""Issuer-level alerts are not security-specific cash settlements."""
from datetime import date
from pathlib import Path
import csv
import json
import re

import pandas as pd
from panel import session_index
from research.panel import settlements
from research.panel.checks import digest
from score import read_seals

DETAILS = "423e3a0453de1e009c1747596c0f0ed0383d27fe8143f403805df4228a55e00d"
REVIEW = Path(__file__).resolve().parents[3]/"data/raw/filing-details/inspection.json"


def inspection():
    if digest(REVIEW)!="f4d5460326d9ac1e407be608142153ead526138bf0aca2d33c722237c34b60b4":
        raise ValueError("changed public filing review")
    return json.loads(REVIEW.read_text())


def validate_detail(row):
    accession, cik = row["accession"], row["cik"]
    if not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}",accession) or not re.fullmatch("[0-9]{10}",cik):
        raise ValueError("invalid document key")
    base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-','')}"
    if row["url"] != f"{base}/{accession}-index.htm":
        raise ValueError("document identity mismatch")
    if row["form"] not in {"10-K","8-K"} or not re.fullmatch(
            r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d",row["accepted"]):
        raise ValueError("missing form or acceptance clock")
    return cik, accession


def first_session(idx, filed, accepted):
    # Filing detail displays the original EDGAR wall clock. Do not convert it twice.
    cutoff = max(pd.Timestamp(filed),pd.Timestamp(accepted).normalize())
    return idx[idx.searchsorted(cutoff, side="right")]


def clocks(root, raw, out):
    path = raw/"filing-details/inspected.json"
    if digest(path)!=DETAILS:
        raise ValueError("unreviewed metadata transcription")
    details = json.loads(path.read_text())["records"]
    docs = {validate_detail(x):x for x in details}
    if len(docs)!=len(details):
        raise ValueError("duplicate accession evidence")
    slots = []
    idx = session_index()
    for item in read_seals(root):
        x = item["estimate"]
        case = item["case"]
        k = (case["cik"],case["accession"])
        row = docs.get(k)
        if not row or row["form"]!="10-K" or row["filed"]!=x["filed"][:10] or row["period"]!=x["fiscal_end"][:10]:
            raise ValueError("missing or inconsistent annual filing")
        first = first_session(idx,row["filed"],row["accepted"])
        delta = (pd.Timestamp(row["accepted"])-pd.Timestamp(x["accepted"])).total_seconds()
        slots.append(dict(**row,observed=case["observed_on"],mirror=x["accepted"],
            shift_seconds=int(delta),primary_first=first,prior_first=pd.Timestamp(x["available_from"]),
            on_time=first<=pd.Timestamp(case["observed_on"])))
    table = pd.DataFrame(slots)
    table.to_parquet(out/"timing.parquet",index=False)
    filings = table.drop_duplicates(["cik","accession"])
    extra = inspection()["inspection"]
    checked = {k[1] for k,v in docs.items() if v["form"]=="8-K" and "2.02" in v["items"]}
    checked.update(x["accession"] for x in extra if "2.02" in x["items"])
    events = pd.read_parquet(root/"incidents/event_link.parquet")
    if not checked<=set(events.accession):
        raise ValueError("unknown 8-K")
    events["item_confirmed"] = events.accession.isin(checked)
    events.to_parquet(out/"items.parquet",index=False)
    return dict(originals=len(filings),windows=len(table),exact_clocks=int((filings.shift_seconds==0).sum()),
            offsets=filings.shift_seconds.value_counts().to_dict(),
            conflicts=int((table.shift_seconds!=0).sum()),
            changed_first_sessions=int((table.primary_first!=table.prior_first).sum()),
            late=int((~table.on_time).sum()),nearby_8k=events.accession.nunique(),
            primary_results_items=len(checked),
            missing_item_detail=events[~(events.detail_present | events.item_confirmed)].accession.nunique(),
            action="NO_ACTION",full_submission_replay=False)


def classify(notice, candidate):
    if candidate["cik"]!=notice["cik"] or candidate["share_class"]!="COM":
        return "unresolved"
    if notice["instrument"] not in ("preferred_purchase_rights","convertible_preferred_unit"):
        return "unresolved"
    if not (notice["extinguished"]<=notice["filed"]<=notice["planned_removal"]):
        raise ValueError("inconsistent notice clock")
    return "other_instrument"


def exits(root, out):
    evidence = inspection()
    notices = {n["accession"]:n for n in evidence["notices"]}
    watch = pd.read_parquet(root/"incidents/watch.parquet")
    watch["origin"] = pd.to_datetime(watch.origin)
    keys = pd.read_parquet(root/"candidates/candidates.parquet",columns=["cik","day","share_class","cusip"])
    audit = watch.merge(keys,left_on=["cik","origin"],right_on=["cik","day"],validate="many_to_one",how="left")
    results = []
    for x in audit.to_dict("records"):
        notice = notices.get(x["accession"])
        if not notice or x["form"]!="25-NSE" or str(pd.Timestamp(x["filed"]).date())!=notice["filed"]:
            raise ValueError("unreviewed notice")
        results.append(classify(notice,x))
    audit["classification"] = results
    audit.to_parquet(out/"notices.parquet",index=False)
    terms = Path(settlements.__file__).with_name("settlement_sources.csv")
    if settlements.digest(terms.read_bytes().replace(b"\r\n",b"\n"))!=settlements.SOURCE_HASH:
        raise ValueError("settlement contract changed")
    with terms.open() as f:
        by_id = {x["accession"]:x for x in csv.DictReader(f)}
    idx = session_index()
    rows = []
    for mark in evidence["marks"]:
        term = by_id[mark["accession"]]
        last = idx[idx.get_loc(pd.Timestamp(term["effective"]))-1].date()
        if (term["kind"]!="cash" or term["special_usd"] or mark["old_security_id"]!=term["security_id"]
                or last!=date.fromisoformat(mark["session"]) or float(term["cash_usd"])!=mark["cash"]):
            raise ValueError("term or clock mismatch")
        unverified = settlements.Mark(term["security_id"], last, mark["close"], digest(REVIEW))
        if settlements.gross_exit_return(term,last,unverified) is not None:
            raise ValueError("unverified exit admitted")
        rows.append(dict(session=mark["session"],close=mark["close"],cash=mark["cash"],
                    conditional_basis_points=1e4*(mark["cash"]/mark["close"]-1)))
    pd.DataFrame(rows).to_csv(out/"entitlements.csv",index=False)
    return dict(notices=audit.accession.nunique(),windows=len(audit),
                excluded_other_class=results.count("other_instrument"),
                unresolved=results.count("unresolved"),conditional_cash_cases=len(rows),
                authenticated_exit_returns=0,execution_allowed=False,action="NO_ACTION")
