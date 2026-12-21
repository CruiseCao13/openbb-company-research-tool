"""Test the reported equity-method line and bucket clock disagreements without relabeling data."""
import json
from urllib.parse import urlsplit
import pandas as pd

from research.panel.checks import digest

PIN = "8f7fe7c957b2b5a7a114eaa22ae903d73fe7e84c85d6c0843279e174b1e7d9a1"


def reconciled(row):
    url = urlsplit(row.document)
    expected = f"/Archives/edgar/data/{int(row.cik)}/{row.accession.replace('-','')}/"
    if (url.scheme!="https" or url.netloc!="www.sec.gov" or not url.path.startswith(expected)
            or "/" in url.path[len(expected):] or not url.path.endswith(".htm")):
        raise ValueError("filing identity mismatch")
    return row.implied-row.alternative==row.affiliate_usd


def audit(root,raw,out):
    path = raw/"statement-checks/affiliates.json"
    if digest(path)!=PIN:
        raise ValueError("different financial statement transcription")
    docs = pd.DataFrame(json.loads(path.read_text()))
    x = pd.read_parquet(root/"coverage_gap/excluded.parquet")
    conflicts = x[x.tax_reason.eq("pretax_not_reported") & x.alternate_agrees.eq(False)]
    if set(conflicts.accession)!=set(docs.accession):
        raise ValueError("unaudited primary document")
    y = conflicts.merge(docs,on="accession",validate="many_to_one")
    y["explained"] = [reconciled(r) for r in y.itertuples()]
    y.to_parquet(out/"differences.parquet",index=False)
    return dict(originals=y.accession.nunique(),issuers=y.cik.nunique(),windows=len(y),
        explained=int(y.explained.sum()),remaining=int((~y.explained).sum()),
        verified_formula_substitutions=0,action="NO_ACTION")


def bucket(x):
    floor = x.accepted.dt.floor("min")
    offset = (x.comparison-floor).dt.total_seconds()/60
    dst = floor.dt.tz_localize("America/New_York",ambiguous="NaT",nonexistent="NaT")
    local = dst.dt.tz_convert("UTC").dt.tz_localize(None)
    hours = (local-floor).dt.total_seconds()/60
    cls = pd.Series("other",index=x.index)
    cls.loc[x.comparison.isna()] = "missing"
    cls.loc[offset.eq(0)] = "same_minute"
    cls.loc[offset.eq(1)] = "following_minute"
    cls.loc[offset.eq(hours)] = "utc_offset"
    cls.loc[offset.eq(hours+1)] = "utc_offset_plus_minute"
    cls.loc[x.result.eq("session_disagreement")] = "different_session"
    return cls


def clocks(root,out):
    x = pd.read_parquet(root/"vintages/comparisons.parquet")
    x["classification"] = bucket(x)
    x["year"] = x.filed.dt.year
    x.groupby(["year","classification"]).size().rename("n").reset_index().to_parquet(
        out/"counts.parquet",index=False)
    y = pd.read_parquet(root/"vintages/coverage.parquet")
    return dict(panel=x.classification.value_counts().to_dict(),windows=bucket(y).value_counts().to_dict(),
        timing_corrections=0,action="NO_ACTION")
