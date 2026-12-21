"""Score only after reconciling the public formation pins to the new release."""
import json
from pathlib import Path

import pandas as pd

import score
from broader import Release
from research.panel.checks import digest

HERE = Path(__file__).resolve().parent
PINS = HERE.parents[1]/"docs/runtime/extension-lock.json"


def measure(root, out):
    meta = json.loads(PINS.read_text())
    if (meta["protocol_sha256"]!=digest(PINS.with_name("extension.md")) or
            meta["holdings_sha256"]!=digest(HERE/"holdings.json") or
            meta["base"]!=json.loads(score.LOCK.read_text())["base"]):
        raise ValueError("changed release or study plan")
    prior = pd.read_parquet(root/"candidates/candidates.parquet",columns=["cik","day"])
    new = pd.read_parquet(root/"additional_candidates/candidates.parquet",columns=["cik","day"])
    if len(prior.merge(new,on=["cik","day"],validate="1:1")):
        raise ValueError("repeated candidate")
    # worker launches each release in a dedicated interpreter. Always restore the original.
    original = score.LOCK
    try:
        score.LOCK = PINS
        release = Release(root)
        records = score.read_seals(release)
        if len(records)!=meta["origins"] or len({x["case"]["cik"] for x in records})!=meta["issuers"]:
            raise ValueError("unexpected manifest cardinality")
        result = score.score(release,out)
    finally:
        score.LOCK = original
    a = pd.read_parquet(root/"score/scored.parquet")
    b = pd.read_parquet(out/"scored.parquet")
    union = pd.concat([a,b],ignore_index=True)
    if union.duplicated(["cik","day"]).any():
        raise ValueError("duplicate evaluated observation")
    result["distinct_counts"] = dict(issuers=union.cik.nunique(),observations=len(union),
        dates=union.day.nunique(),new_issuers=len(set(b.cik)-set(a.cik)))
    return result
