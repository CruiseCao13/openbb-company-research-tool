"""Apply the frozen selection contrast to each additional cohort separately."""
import json

import pandas as pd
from pool import Paths
import score
import selection


def evaluate(root,out,cohort):
    if cohort not in {"extra","pool"}:
        raise ValueError("unknown cohort")
    candidates,results,pins = (("additional_candidates","extended_score","extension-lock.json")
        if cohort=="extra" else ("pool_candidates","pool_score","pool-lock.json"))
    routes = {"market/bars.parquet":cohort+"_prices/bars.parquet",
        "candidates/candidates.parquet":candidates+"/candidates.parquet",
        "score/scored.parquet":results+"/scored.parquet","score/missing.json":results+"/missing.json"}
    for year in range(2015,2020):
        folder = "lock"+str(year)
        routes[folder] = cohort+"_"+folder
        routes[folder+"/exclusions.json"] = cohort+"_"+folder+"/exclusions.json"
    original = score.LOCK
    try:
        score.LOCK = original.with_name(pins)
        return selection.evaluate(Paths(root,routes),out)
    finally:
        score.LOCK = original


def pooled(root,out):
    locations = ["selection","extra_contrast","pool_contrast"]
    data = pd.concat([pd.read_parquet(root/x/"coverage.parquet") for x in locations])
    if data.duplicated(["cik","day"]).any():
        raise ValueError("overlapping controls")
    observed = data[data.status=="observed"]
    if observed.arm.eq("selected").sum()!=sum(
            json.loads((root/n/"result.json").read_text())["observed"]
            for n in ("score","extended_score","pool_score")):
        raise ValueError("incomplete selected histories")
    observed.groupby(["day","arm"]).stock.agg(["size","mean"]).reset_index().to_parquet(
        out/"means.parquet",index=False)
    return dict(**selection.contrast(observed),origins=len(data),observed=len(observed),
                control_observations=int(observed.arm.eq("control").sum()),
                control_issuers=observed[observed.arm=="control"].cik.nunique(),
                strict_admissions=0,action="NO_ACTION")
