"""Score the two final blocks after verifying the published annual formation pins."""
import json
from pathlib import Path

import pandas as pd

import confirm
import score
from panel import connect, session_index
from pool import Paths
from primary import first_session, validate_detail
from research.panel.checks import digest

DOCS = Path(__file__).resolve().parents[2]/"docs/runtime"
LATE = "4742bce153154773c91864247ac143ca7ae1db430a51eb59f0ed7253581a2453"
TIERS = ("tier1","tier2")


def release(root, tier):
    if tier not in TIERS:
        raise ValueError("unregistered formation block")
    pin = DOCS/(tier+"-lock.json")
    meta = json.loads(pin.read_text())
    if (meta["tier"]!=tier or meta["action"]!="NO_ACTION" or
            meta["base"]!=json.loads((DOCS/"origin-lock.json").read_text())["base"] or
            meta["protocol_sha256"]!=digest(DOCS/"replication.md") or
            meta["holdings_sha256"]!=digest(Path(__file__).with_name("holdings.json")) or
            set(meta["years"])!={str(i) for i in range(2015,2020)}):
        raise ValueError("unexpected policy or roster")
    routes = {"market/bars.parquet":tier+"_prices/bars.parquet"}
    for year in meta["years"]:
        for prefix in ("lock","extra_lock"):
            routes[prefix+year] = tier+"_lock"+year
    return Paths(root,routes),pin,meta


def check_population(root):
    labels = ("candidates","additional_candidates","pool_candidates","tier1_candidates","tier2_candidates")
    data = pd.concat([pd.read_parquet(root/x/"candidates.parquet",columns=["cik","day"]) for x in labels])
    if data.duplicated(["cik","day"]).any():
        raise ValueError("overlapping candidate populations")
    return data


def clock(root,raw,item):
    case,estimate = item["case"],item["estimate"]
    path = raw/"statement-checks/late-annual.json"
    if digest(path)!=LATE:
        raise ValueError("unexpected annual reference")
    detail = json.loads(path.read_text())
    key = (case["cik"],case["accession"])
    if key==validate_detail(detail):
        if (detail["filed"]!=estimate["filed"][:10] or detail["period"]!=estimate["fiscal_end"][:10]
                or pd.Timestamp(detail["accepted"])!=pd.Timestamp(estimate["accepted"])):
            raise ValueError("new original differs")
    else:
        old = pd.read_parquet(root/"vintages/coverage.parquet")
        reviewed = old[old.cik.eq(key[0]) & old.accession.eq(key[1])]
        if (reviewed.empty or not reviewed.kind.isin(["exact","same_clock"]).all()
                or not reviewed.accepted.eq(pd.Timestamp(estimate["accepted"])).all()):
            raise ValueError("unverified historical filing")
    first = first_session(session_index(),estimate["filed"],estimate["accepted"])
    if first!=pd.Timestamp(estimate["available_from"]) or first>pd.Timestamp(case["observed_on"]):
        raise ValueError("filing not available")


def run(root,raw,out,tier):
    view,pin,meta = release(root,tier)
    check_population(root)
    original = score.LOCK,confirm.PINS
    try:
        score.LOCK = confirm.PINS = pin
        cases = score.read_seals(view)
        if (len(cases)!=meta["origins"] or len({r["case"]["cik"] for r in cases})!=meta["issuers"]):
            raise ValueError("unexpected block cardinality")
        for item in cases:
            clock(root,raw,item)
        result = score.score(view,out)
        # Each worker runs in a separate interpreter. The existing R verifier reads
        # the local summary before publication. It checks every 21-session book.
        (out/"result.json").write_text(json.dumps(result,default=int,allow_nan=False))
        for f in ("paths.parquet","scored.parquet","actions.csv","result.json"):
            view.routes["extended_score/"+f] = out/f
        result["review"] = confirm.verify(view,out)
        return result
    finally:
        score.LOCK,confirm.PINS = original


def totals(root,out):
    universe = check_population(root)
    parts = ["score","extended_score","pool_score","close_tier1","close_tier2"]
    frames = [pd.read_parquet(root/p/"scored.parquet") for p in parts]
    all_cases = pd.concat(frames,ignore_index=True)
    if all_cases.duplicated(["cik","day"]).any():
        raise ValueError("overlapping outcomes")
    summaries = [json.loads((root/p/"result.json").read_text()) for p in parts]
    sums = {k:sum(f[k] for f in summaries) for k in (
        "origins","observed","actions","compliant_holds","missed_holds","strict_origins")}
    if (sums["observed"]!=len(all_cases) or sums["actions"]!=6*len(all_cases) or
            any(r["action"]!="NO_ACTION" or r["execution_allowed"] for r in summaries)):
        raise ValueError("unexpected decision count or authority")
    keys = pd.concat([pd.read_parquet(root/p/"actions.parquet").query("action=='hold'")
                      for p in parts[-2:]],ignore_index=True)
    with connect() as db:
        db.register("recent",keys)
        db.read_parquet(str(root/"master/master.parquet")).create_view("m")
        notices = db.sql("""
            select distinct recent.cik,recent.day,m.accession,m.form,m.filed
            from recent join m on recent.cik=m.cik
            where m.form in ('25','25-NSE') and m.filed between recent.day::date-interval 1 year
              and recent.end::date
        """).df()
    notices.to_parquet(out/"notices.parquet",index=False)
    return dict(**sums,candidates=len(universe),candidate_issuers=universe.cik.nunique(),
                firms=all_cases.cik.nunique(),dates=all_cases.day.nunique(),
                new_notice_windows=len(notices.drop_duplicates(["cik","day"])),
                new_clocks_verified=sum(r["origins"] for r in summaries[-2:]),
                r_check="VERIFIED",action="NO_ACTION",scientifically_validated=False)
