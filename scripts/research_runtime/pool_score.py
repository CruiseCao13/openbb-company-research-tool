"""Apply unchanged admission, pricing and independent R review to the next roster."""
from contextlib import contextmanager
import json
from pathlib import Path

import pandas as pd
import confirm
import score
from pool import Paths
from research.panel.checks import digest

HERE = Path(__file__).resolve().parent
PINS = HERE.parents[1]/"docs/runtime/pool-lock.json"


@contextmanager
def release(root):
    meta = json.loads(PINS.read_text())
    if (meta["protocol_sha256"]!=digest(PINS.with_name("pool.md")) or
            meta["holdings_sha256"]!=digest(HERE/"holdings.json") or
            meta["base"]!=json.loads(score.LOCK.read_text())["base"] or
            set(meta["years"])!={str(y) for y in range(2015,2020)}):
        raise ValueError("wrong inputs or policy")
    routes = {"market/bars.parquet":"pool_prices/bars.parquet",
              "additional_candidates/candidates.parquet":"pool_candidates/candidates.parquet"}
    for year in meta["years"]:
        for prefix in ("lock","extra_lock"):
            routes[prefix+year]="pool_lock"+year
    for name in ("paths.parquet","scored.parquet","actions.csv","result.json"):
        routes["extended_score/"+name]="pool_score/"+name
    paths = Paths(root,routes)
    previous = score.LOCK,confirm.PINS
    try:
        score.LOCK = confirm.PINS = PINS
        records = score.read_seals(paths)
        if (len(records)!=meta["origins"] or
                len({r["case"]["cik"] for r in records})!=meta["issuers"]):
            raise ValueError("roster manifest differs")
        yield paths
    finally:
        score.LOCK,confirm.PINS = previous


def measure(root,out):
    candidates = pd.concat([pd.read_parquet(root/d/"candidates.parquet",columns=["cik","day"])
                       for d in ("candidates","additional_candidates","pool_candidates")])
    if candidates.duplicated(["cik","day"]).any():
        raise ValueError("repeated candidate")
    with release(root) as paths:
        stats = score.score(paths,out)
    frames = [pd.read_parquet(folder/"scored.parquet") for folder in
              (root/"score",root/"extended_score",out)]
    union = pd.concat(frames,ignore_index=True)
    if union.duplicated(["cik","day"]).any():
        raise ValueError("overlapping decisions")
    stats["distinct_counts"] = dict(issuers=union.cik.nunique(),observations=len(union),
        dates=union.day.nunique(),screened_candidates=len(candidates),screened_issuers=candidates.cik.nunique())
    return stats


def verify(root,out):
    with release(root) as paths:
        return confirm.verify(paths,out)
