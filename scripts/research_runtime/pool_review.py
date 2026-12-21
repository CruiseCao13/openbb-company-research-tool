"""Check previously reviewed original annual filing and exchange metadata without backfilling."""
import pandas as pd
from pool_score import release
import confirm
import issue_scope


def verify_scope(root,raw,out):
    with release(root) as paths:
        result = confirm.clock_check(paths,raw,out)
    alerts = pd.read_parquet(out/"alerts.parquet")
    docs = issue_scope.lookup(raw)
    alerts["review"] = [issue_scope.assess(r,docs) if r["class_review"]=="unresolved"
                        else r["class_review"] for r in alerts.to_dict("records")]
    alerts.to_parquet(out/"issue_review.parquet",index=False)
    remain = alerts[alerts.review=="unresolved"]
    x = pd.read_parquet(out/"annual.parquet")
    old = pd.read_parquet(root/"annual_review/windows.parquet")
    counts = pd.concat([old[["cik","accession"]],x[["cik","accession"]]]).drop_duplicates()
    result.update(unresolved_after_review=remain.accession.nunique(),
                  remaining_windows=len(remain.drop_duplicates(["cik","day"])),
                  total_originals=len(counts),new_originals=len(counts)-old.accession.nunique(),
                  authenticated_exit_returns=0)
    return result
