"""Test whether broadening the fixed manager ranking adds any new eligible origins."""
from pathlib import Path

import pandas as pd

import pool
from panel import connect


def earlier(wave):
    if wave not in ("tier1","tier2"):
        raise ValueError("unregistered manager tier")
    return ["pool"] if wave=="tier1" else ["pool","tier1"]


def prepare(root,raw,out,wave):
    # Keep the 64 anchors. Removing only previously examined subsequent ranks
    # gives consecutive blocks of 448 using the unmodified eligibility query.
    before = earlier(wave)
    seen = [root/"market/positions.parquet"]+[root/k/"reports.parquet" for k in before]
    prior = [pd.read_parquet(f,columns=["manager"]).drop_duplicates() for f in seen]
    roster = pd.concat(prior,ignore_index=True)
    if roster.manager.duplicated().any():
        raise ValueError("overlapping preceding rosters")
    roster.to_parquet(out/"used.parquet",index=False)
    routes = {"market/positions.parquet":out/"used.parquet"}
    counts = pool.prepare(pool.Paths(root,routes),raw,out)
    reports = pd.read_parquet(out/"reports.parquet",columns=["manager","rank_id"])
    new = reports.drop_duplicates()
    start = 65+448*len(before)
    if (len(new)!=448 or new.manager.isin(roster.manager).any() or
            sorted(new.rank_id.tolist())!=list(range(65,513))):
        raise ValueError("incomplete rank block")
    new.assign(absolute_rank=new.rank_id+start-65).to_parquet(out/"ranks.parquet",index=False)
    return dict(**counts,first_rank=start,last_rank=start+447)


def paths(root,wave):
    earlier(wave)
    routes = {"pool/result.json":wave+"/result.json",
              "pool/positions.parquet":wave+"/positions.parquet",
              "pool_links":wave+"_links","pool_links/links.parquet":wave+"_links/links.parquet",
              "pool_prices/bars.parquet":wave+"_prices/bars.parquet",
              "pool_candidates":wave+"_candidates",
              "pool_candidates/candidates.parquet":wave+"_candidates/candidates.parquet"}
    for i in range(28):
        routes[f"pool_group_{i:02d}"]=f"{wave}_group_{i:02d}"
    return pool.Paths(root,routes)


def candidates(root,out,wave):
    dirs = ["additional_candidates"]+[k+"_candidates" for k in earlier(wave)]
    frames = [pd.read_parquet(root/k/"candidates.parquet",columns=["cik","day"]) for k in dirs]
    excluded = pd.concat(frames,ignore_index=True)
    if excluded.duplicated(["cik","day"]).any():
        raise ValueError("ambiguous preceding population")
    # Temporary input is kept in a separate directory from the formation output.
    import tempfile
    with tempfile.TemporaryDirectory(dir=out) as stage:
        excluded.to_parquet(Path(stage)/"candidates.parquet",index=False)
        view = paths(root,wave)
        view.routes["additional_candidates"]=Path(stage)
        return pool.identify(view,out)


def prices(root,raw,out,wave):
    # The first release still takes precedence. Reuse every other cached ticker.
    dirs = ["extra_prices"]+[k+"_prices" for k in earlier(wave)]
    cache = out/"prior.parquet"
    with connect() as db:
        for i,folder in enumerate(dirs):
            db.read_parquet(str(root/folder/"bars.parquet")).create_view(f"x{i}")
        tables = " union all by name ".join(f"select *, {i} priority from x{i}" for i in range(len(dirs)))
        db.sql(f"""select * exclude(priority) from ({tables})
                   qualify priority=min(priority) over(partition by ticker)""").write_parquet(
                       str(cache),compression="zstd")
    view = paths(root,wave)
    view.routes["extra_prices/bars.parquet"]=cache
    result = pool.prices(view,raw,out)
    cache.unlink()
    return result


def evaluate(root,raw,out,name):
    wave,_,step = name.partition("_")
    view = paths(root,wave)
    if not step:
        return prepare(root,raw,out,wave)
    if step.startswith("group_"):
        return pool.match(view,out,int(step[-2:]))
    if step=="links":
        return pool.combine(view,out)
    if step=="candidates":
        return candidates(root,out,wave)
    if step=="prices":
        return prices(root,raw,out,wave)
    if step.startswith("lock"):
        return pool.form(view,out,int(step[-4:]))
    raise ValueError("unknown stage")
