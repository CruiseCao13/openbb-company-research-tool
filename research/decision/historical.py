"""Two separate operations. Lock origin records before opening future returns."""
from collections import Counter
import json
from pathlib import Path
import sys

import duckdb
import numpy as np
import pandas as pd

from research.execution import funding, mark, outcome
from research.panel.build import checked
from research.panel.checks import digest

from .context import KEYS, assemble
from .review import ACTIONS, MARKET_PROXY, Case, compare

POLICY = Path(__file__).with_name("protocol.json")
PIN = "19dba4c640e5d5bf855317bf7bf99ab957fb2a8805539027ffd8d0da243bfaf2"


def _policy():
    checked(POLICY, PIN)
    return json.loads(POLICY.read_text())


def _write(path, value):
    with path.open("x") as f:
        json.dump(value, f, indent=2, sort_keys=True, allow_nan=False,
                  default=lambda x: x.item() if isinstance(x, np.generic) else str(x))
        f.write("\n")
    return digest(path)


def _iso(t):
    return pd.Timestamp(t).date().isoformat()


def _case(row, risk, history, end, p):
    """All inputs except calendar dates are observed by the signal close."""
    sid, market = row.security_id, MARKET_PROXY
    if (len(risk) != 127 or not risk.day.is_monotonic_increasing
            or risk.day.iloc[-1] != row.day or not risk.class_match.all()
            or not risk.security_id.eq(sid).all() or not risk.cik.eq(row.cik).all()
            or not risk.cusip.eq(row.cusip).all() or not risk.share_class.eq(row.share_class).all()
            or not risk.observed_on.eq(row.day).all()):
        raise ValueError("broken identity or risk clock")
    r = risk.iloc[1:].merge(history, on="day", validate="one_to_one", how="left")
    if not r.day.equals(history.day.reset_index(drop=True)):
        raise ValueError("missing or inconsistent sessions")
    paths = r[["stock_return", "market_return", "rf"]].to_numpy(float)
    if not np.isfinite(paths).all() or np.min(paths) <= -1:
        raise ValueError("missing returns or extinguished issue")
    dollars = r.dollars.tail(20).to_numpy(float)
    if not np.isfinite(dollars).all() or min(dollars) <= 0:
        raise ValueError("missing liquidity")
    joint = (1 + paths.reshape(6, 21, 3)).prod(axis=1) - 1
    scenarios = [dict(name=f"block-{j+1}", probability=1/6,
                      returns={sid: float(stock), market: float(index)}, cash=float(rf))
                 for j, (stock, index, rf) in enumerate(joint)]
    stress = {name: dict(zip([sid, market], values, strict=True))
              for name, values in p["stress_stock_market"].items()}
    return Case(
        as_of=_iso(row.as_of), observed_on=_iso(row.day), horizon_end=_iso(end),
        issue=sid, benchmark=market, cik=row.cik, accession=row.accession,
        price=float(row.price), market_condition="gap", scenarios=scenarios,
        current={sid: p["opening_weight"], market: 0.}, add_weight=p["increment"],
        history_source="archived issue-adjusted returns, French daily market and RF",
        assumptions_source=PIN, daily_returns={sid: paths[:, 0].tolist(), market: paths[:, 1].tolist()},
        sessions=[_iso(d) for d in r.day], stress=stress,
        median_dollar_volume={sid: float(np.median(dollars)), market: None},
        budgets=dict(p["capital"], max_weight={sid: p["issuer_cap"], market: p["capital"]["max_gross"]},
                     max_es_contribution={sid: p["asset_es_limit"], market: p["asset_es_limit"]}),
        **{key: p[key] for key in ("reduce_fraction", "one_way_bps", "participation_cap",
                                  "uncertainty_margin", "probability_radius")},
    )


def _attach_h5(evidence, h5, row):
    match = h5[(h5.security_id == row.security_id) & (h5.day == row.day)
               & (h5.cik == row.cik) & (h5.accession == row.accession)]
    if len(match) != 1 or match.iloc[0].h5_status != "risk_only":
        evidence["auxiliary"].append("h5_unavailable")
        return
    r = match.iloc[0]
    if not (r.h5_train_through < row.day and 0 <= r.h5_base <= 1 and 0 <= r.h5_plus <= 1):
        raise ValueError("invalid training or probability clock")
    evidence["h5"] = dict(base=float(r.h5_base), plus=float(r.h5_plus),
                          through=_iso(r.h5_train_through), calibrated=False,
                          training_n=int(r.h5_training_n), clock=r.h5_clock,
                          scope="next calendar month worst daily loss above 2 percent, risk only")
    evidence["auxiliary"].append("h5_uncalibrated_reconstructed_clock")


def lock(snapshot, data, run, dest):
    p = _policy()
    dest.mkdir(parents=True, exist_ok=False)
    database = snapshot / "verified.duckdb"
    pins = json.loads((run / "alignment/summary.json").read_text())["inputs_sha256"]
    for name, source in [("database", database), ("estimates", run / "values/estimates.parquet"),
                         ("day_quality", data / "quality/daily.parquet")]:
        checked(source, pins[name])
    estimates = pd.read_parquet(run / "alignment/estimates.parquet")
    risks = pd.read_parquet(run / "alignment/risk.parquet")
    h5 = pd.read_parquet(run / "stats/context.parquet", columns=[
        *KEYS, "h5_status", "h5_base", "h5_plus", "h5_train_through", "h5_training_n", "h5_clock"])
    rejected, files, issuers = {}, {}, set()
    with duckdb.connect(str(database), read_only=True) as db:
        db.register("q", db.read_parquet(str(data / "quality/daily.parquet")))
        for row in estimates.loc[estimates.bounded_forecast].itertuples():
            if not row.provisional_chain:
                rejected[str(row.row_id)] = "class_or_clock_gap"
                continue
            risk = risks[risks.row_id == row.row_id].sort_values("day").reset_index(drop=True)
            hist = db.execute("""
                select c.day, f.RF as rf, d.px_close*d.volume as dollars,
                       q.unresolved_material as material, q.linked_adjusted_day as covered
                from calendar c left join ff_ff5_daily f on f.date=c.day
                left join daily d on d.day=c.day and d.security_id=?
                left join q on q.security_id=d.security_id and q.date=c.day
                where c.day>? and c.day<=? order by c.day
            """, [row.security_id, risk.day.iloc[0], row.day]).df()
            if hist.material.fillna(True).any():
                rejected[str(row.row_id)] = "material_or_unclassified_day"
                continue
            # Only future calendar dates, never marks or a test for outcome availability.
            dates = db.execute("select day from calendar where day>? order by day limit 22",
                               [row.day]).fetchall()
            if len(dates) != 22 or _iso(dates[0][0]) != _iso(row.as_of):
                raise ValueError("missing calendar")
            case = _case(row, risk, hist, dates[-1][0], p)
            evidence = assemble(case, run / "values", data, snapshot)
            if not evidence.get("bounded_paths") or "market_price_conflict" in evidence["blockers"]:
                raise ValueError("no unambiguous dated valuation")
            evidence.update(cusip=row.cusip, share_class=row.share_class,
                            linked_sessions=int(hist.covered.sum()), policy_sha256=PIN)
            if not hist.covered.eq(True).all():
                evidence["blockers"].append("incomplete_126_session_verification")
            _attach_h5(evidence, h5, row)
            record = compare(case, evidence)
            if record["current_review"]["current"] is None:
                raise ValueError("risk computation rejected")
            record["probability_basis"] = "six backward 21-session blocks, uncalibrated"
            file = f"origin-{row.row_id:03}.json"
            files[file] = _write(dest / file, {"case": case.model_dump(), "record": record})
            issuers.add(row.cik)
    manifest = {"policy_sha256": PIN, "database": pins["database"], "origins": len(files),
                "issuers": len(issuers), "rejected": rejected, "records": files,
                "action": "NO_ACTION", "independently_certified": 0}
    return _write(dest / "lock.json", manifest)

