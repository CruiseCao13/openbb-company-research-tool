"""Two separate operations. Lock origin records before opening future returns."""

import json
import sys
from collections import Counter
from pathlib import Path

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
        json.dump(
            value,
            f,
            indent=2,
            sort_keys=True,
            allow_nan=False,
            default=lambda x: x.item() if isinstance(x, np.generic) else str(x),
        )
        f.write("\n")
    return digest(path)


def _iso(t):
    return pd.Timestamp(t).date().isoformat()


def _case(row, risk, history, end, p):
    """All inputs except calendar dates are observed by the signal close."""
    sid, market = row.security_id, MARKET_PROXY
    if (
        len(risk) != 127
        or not risk.day.is_monotonic_increasing
        or risk.day.iloc[-1] != row.day
        or not risk.class_match.all()
        or not risk.security_id.eq(sid).all()
        or not risk.cik.eq(row.cik).all()
        or not risk.cusip.eq(row.cusip).all()
        or not risk.share_class.eq(row.share_class).all()
        or not risk.observed_on.eq(row.day).all()
    ):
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
    scenarios = [
        {
            "name": f"block-{j + 1}",
            "probability": 1 / 6,
            "returns": {sid: float(stock), market: float(index)},
            "cash": float(rf),
        }
        for j, (stock, index, rf) in enumerate(joint)
    ]
    stress = {
        name: dict(zip([sid, market], values, strict=True))
        for name, values in p["stress_stock_market"].items()
    }
    return Case(
        as_of=_iso(row.as_of),
        observed_on=_iso(row.day),
        horizon_end=_iso(end),
        issue=sid,
        benchmark=market,
        cik=row.cik,
        accession=row.accession,
        price=float(row.price),
        market_condition="gap",
        scenarios=scenarios,
        current={sid: p["opening_weight"], market: 0.0},
        add_weight=p["increment"],
        history_source="archived issue-adjusted returns, French daily market and RF",
        assumptions_source=PIN,
        daily_returns={sid: paths[:, 0].tolist(), market: paths[:, 1].tolist()},
        sessions=[_iso(d) for d in r.day],
        stress=stress,
        median_dollar_volume={sid: float(np.median(dollars)), market: None},
        budgets=dict(
            p["capital"],
            max_weight={sid: p["issuer_cap"], market: p["capital"]["max_gross"]},
            max_es_contribution={sid: p["asset_es_limit"], market: p["asset_es_limit"]},
        ),
        **{
            key: p[key]
            for key in (
                "reduce_fraction",
                "one_way_bps",
                "participation_cap",
                "uncertainty_margin",
                "probability_radius",
            )
        },
    )


def _attach_h5(evidence, h5, row):
    match = h5[
        (h5.security_id == row.security_id)
        & (h5.day == row.day)
        & (h5.cik == row.cik)
        & (h5.accession == row.accession)
    ]
    if len(match) != 1 or match.iloc[0].h5_status != "risk_only":
        evidence["auxiliary"].append("h5_unavailable")
        return
    r = match.iloc[0]
    if not (
        r.h5_train_through < row.day and 0 <= r.h5_base <= 1 and 0 <= r.h5_plus <= 1
    ):
        raise ValueError("invalid training or probability clock")
    evidence["h5"] = {
        "base": float(r.h5_base),
        "plus": float(r.h5_plus),
        "through": _iso(r.h5_train_through),
        "calibrated": False,
        "training_n": int(r.h5_training_n),
        "clock": r.h5_clock,
        "scope": "next calendar month worst daily loss above 2 percent, risk only",
    }
    evidence["auxiliary"].append("h5_uncalibrated_reconstructed_clock")


def lock(snapshot, data, run, dest):
    p = _policy()
    dest.mkdir(parents=True, exist_ok=False)
    database = snapshot / "verified.duckdb"
    pins = json.loads((run / "alignment/summary.json").read_text())["inputs_sha256"]
    seal = json.loads(POLICY.with_name("lock.json").read_text())
    checked(run / "stats/context.parquet", seal["context_sha256"])
    for name, source in [
        ("database", database),
        ("estimates", run / "values/estimates.parquet"),
        ("day_quality", data / "quality/daily.parquet"),
    ]:
        checked(source, pins[name])
    estimates = pd.read_parquet(run / "alignment/estimates.parquet")
    risks = pd.read_parquet(run / "alignment/risk.parquet")
    h5 = pd.read_parquet(
        run / "stats/context.parquet",
        columns=[
            *KEYS,
            "h5_status",
            "h5_base",
            "h5_plus",
            "h5_train_through",
            "h5_training_n",
            "h5_clock",
        ],
    )
    rejected, files, issuers = {}, {}, set()
    with duckdb.connect(str(database), read_only=True) as db:
        db.register("q", db.read_parquet(str(data / "quality/daily.parquet")))
        for row in estimates.loc[estimates.bounded_forecast].itertuples():
            if not row.provisional_chain:
                rejected[str(row.row_id)] = "class_or_clock_gap"
                continue
            risk = (
                risks[risks.row_id == row.row_id]
                .sort_values("day")
                .reset_index(drop=True)
            )
            hist = db.execute(
                """
                select c.day, f.RF as rf, d.px_close*d.volume as dollars,
                       q.unresolved_material as material, q.linked_adjusted_day as covered
                from calendar c left join ff_ff5_daily f on f.date=c.day
                left join daily d on d.day=c.day and d.security_id=?
                left join q on q.security_id=d.security_id and q.date=c.day
                where c.day>? and c.day<=? order by c.day
            """,
                [row.security_id, risk.day.iloc[0], row.day],
            ).df()
            if hist.material.fillna(True).any():
                rejected[str(row.row_id)] = "material_or_unclassified_day"
                continue
            # Only future calendar dates, never marks or a test for outcome availability.
            dates = db.execute(
                "select day from calendar where day>? order by day limit 22", [row.day]
            ).fetchall()
            if len(dates) != 22 or _iso(dates[0][0]) != _iso(row.as_of):
                raise ValueError("missing calendar")
            case = _case(row, risk, hist, dates[-1][0], p)
            evidence = assemble(case, run / "values", data, snapshot)
            if (
                not evidence.get("bounded_paths")
                or "market_price_conflict" in evidence["blockers"]
            ):
                raise ValueError("no unambiguous dated valuation")
            evidence.update(
                cusip=row.cusip,
                share_class=row.share_class,
                linked_sessions=int(hist.covered.sum()),
                policy_sha256=PIN,
            )
            if not hist.covered.eq(True).all():
                evidence["blockers"].append("incomplete_126_session_verification")
            _attach_h5(evidence, h5, row)
            record = compare(case, evidence)
            if record["current_review"]["current"] is None:
                raise ValueError("risk computation rejected")
            record["probability_basis"] = "six backward 21-session blocks, uncalibrated"
            file = f"origin-{row.row_id:03}.json"
            files[file] = _write(
                dest / file, {"case": case.model_dump(), "record": record}
            )
            issuers.add(row.cik)
    manifest = {
        "policy_sha256": PIN,
        "database": pins["database"],
        "origins": len(files),
        "issuers": len(issuers),
        "rejected": rejected,
        "records": files,
        "action": "NO_ACTION",
        "independently_certified": 0,
    }
    return _write(dest / "lock.json", manifest)


def _holding(db, case, evidence):
    """Read the mark at the next close and only the following 21 returns."""
    x = db.execute(
        """
        select c.day,d.archive_adjusted as px, f."Mkt-RF"+f.RF as market,f.RF as cash,
               q.unresolved_material as material, q.linked_adjusted_day as verified_day,
               exists(select 1 from links l where l.security_id=d.security_id
                   and l.cik=? and l.cusip=? and l.share_class=?
                   and timezone('America/New_York', l.accepted)::date<c.day
                   and (l.valid_until is null or timezone('America/New_York', l.valid_until)::date>c.day)
                   and not l.collision) as same_class
        from calendar c left join daily d on d.day=c.day and d.security_id=?
        left join ff_ff5_daily f on f.date=c.day
        left join q on q.date=c.day and q.security_id=d.security_id
        where c.day between ? and ? order by c.day
    """,
        [
            case.cik,
            evidence["cusip"],
            evidence["share_class"],
            case.issue,
            case.as_of,
            case.horizon_end,
        ],
    ).df()
    if (
        len(x) != 22
        or not x.day.is_unique
        or _iso(x.day.iloc[0]) != case.as_of
        or _iso(x.day.iloc[-1]) != case.horizon_end
        or not x.same_class.all()
    ):
        return None, "missing_or_changed_class"
    if not np.isfinite(x.px).all() or x.px.min() <= 0 or x.material.fillna(True).any():
        return None, "missing_or_disputed_return"
    x["stock"] = x.px.pct_change(fill_method=None)
    path = x.iloc[1:].copy()
    r = path[["stock", "market", "cash"]].to_numpy(float)
    if not np.isfinite(r).all() or r.min() <= -1:
        return None, "unresolved_horizon"
    return path, None


def _losses(path, amounts, limit):
    # Cash and both holdings drift without rebalancing. First-day risk uses
    # the post-cost NAV. ES is an expectation, not a cap on an observed return.
    returns = path[["stock", "market", "cash"]].to_numpy(float)
    growth = np.vstack([np.ones(3), np.cumprod(1 + returns, axis=0)])
    values = growth * np.asarray(amounts)
    nav = values.sum(axis=1)
    contributions = -returns[:, 0] * values[:-1, 0] / nav[:-1]
    dates = [_iso(d) for d in path.day[contributions > limit]]
    return {
        "stock_budget_miss_days": dates,
        "worst_stock_contribution": float(max(0, contributions.max())),
        "end_nav": float(nav[-1]),
    }


def _outcomes(case, record, path, p):
    sid, m = case.issue, case.benchmark
    equity, market, cash = (1 + path[["stock", "market", "cash"]]).prod().to_list()
    actual = {sid: equity - 1, m: market - 1}
    result = outcome(
        record,
        observed_on=_iso(path.day.iloc[-1]),
        holding_end=case.horizon_end,
        asset_returns=actual,
        cash_return=cash - 1,
    )
    result.update(
        asset_returns=actual,
        cash_return=cash - 1,
        linked_days=int(path.verified_day.sum()),
    )
    for name, item in result["outcomes"].items():
        plan = record["alternatives"][name]
        w = plan["weights"]
        drift = _losses(
            path, [w[sid], w[m], plan["funding"]["residual_cash"]], p["asset_es_limit"]
        )
        if abs(1 + item["net"] - drift["end_nav"]) > 1e-11:
            raise ArithmeticError("wealth does not reconcile")
        item.update(drift)
        item["brier"] = (plan["assumed_loss_mass"] - (item["net"] < 0)) ** 2
    result["flat_start"] = {}
    for key, stock, index in (
        ("cash", 0.0, 0.0),
        ("fixed_stock", p["opening_weight"], 0.0),
        ("fixed_market", 0.0, p["opening_weight"]),
    ):
        target = {sid: stock, m: index}
        book = funding({sid: 0.0, m: 0.0}, target, p["one_way_bps"])
        result["flat_start"][key] = mark(target, book, actual, cash - 1)
    return result


def _aggregate(records):
    summary = {}
    for name in ACTIONS:
        arms = [record["alternatives"][name] for _, record, _ in records]
        valid = [
            (r["alternatives"][name], y["outcomes"][name]) for _, r, y in records if y
        ]
        reasons = Counter(k for a in arms for k in a["hard_vetoes"])
        item = summary[name] = {
            "origins": len(arms),
            "observed": len(valid),
            "states": dict(Counter(a["review_status"] for a in arms)),
            "hard_budget_failures": sum(
                any(x["used"] > x["limit"] for x in a["budget_usage"].values())
                for a in arms
            ),
            "reserve_only": sum(
                any(x["used"] > x["reserved_limit"] for x in a["budget_usage"].values())
                and not any(x["used"] > x["limit"] for x in a["budget_usage"].values())
                for a in arms
            ),
            "hard_reasons": dict(reasons),
            "mean_expected_return": float(
                np.mean([a["expected_return"] for a in arms])
            ),
            "mean_loss_mass": float(np.mean([a["assumed_loss_mass"] for a in arms])),
            "mean_expected_log": float(
                np.mean([a["expected_log_utility"] for a in arms])
            ),
        }
        if valid:
            item.update(
                mean_net=float(np.mean([v["net"] for _, v in valid])),
                losses=sum(v["net"] < 0 for _, v in valid),
                mean_loss_below_principal=float(
                    np.mean([max(0, -v["net"]) for _, v in valid])
                ),
                mean_market_shortfall=float(
                    np.mean([v["market_shortfall"] for _, v in valid])
                ),
                stock_miss_windows=sum(
                    bool(v["stock_budget_miss_days"]) for _, v in valid
                ),
                stock_miss_days=sum(len(v["stock_budget_miss_days"]) for _, v in valid),
                worst_stock_contribution=max(
                    v["worst_stock_contribution"] for _, v in valid
                ),
                misses_despite_budget_screen=sum(
                    bool(v["stock_budget_miss_days"])
                    and all(
                        x["used"] <= x["reserved_limit"]
                        for x in a["budget_usage"].values()
                    )
                    for a, v in valid
                ),
            )
    return summary


def score(snapshot, data, locked, dest):
    """Require the published digest. A changed decision cannot be scored."""
    p = _policy()
    seal = json.loads(POLICY.with_name("lock.json").read_text())
    fingerprint = digest(locked / "lock.json")
    if fingerprint not in (seal["manifest_sha256"], seal["correction_sha256"]):
        raise ValueError("not a precommitted or documented corrected record set")
    manifest = json.loads((locked / "lock.json").read_text())
    checked(snapshot / "verified.duckdb", manifest["database"])
    quality = data / "quality/daily.parquet"
    catalog = POLICY.parents[1] / "data/coverage/catalog.json"
    checked(quality, json.loads(catalog.read_text())["inputs"]["quality/daily.parquet"])
    dest.mkdir(parents=True, exist_ok=False)
    records, missing = [], {}
    with duckdb.connect(str(snapshot / "verified.duckdb"), read_only=True) as db:
        db.register("q", db.read_parquet(str(quality)))
        for name, expected in manifest["records"].items():
            checked(locked / name, expected)
            blob = json.loads((locked / name).read_text())
            case, record = Case.model_validate(blob["case"]), blob["record"]
            path, reason = _holding(db, case, record["evidence"])
            result = None
            if reason:
                missing[name] = reason
            else:
                result = _outcomes(case, record, path, p)
                _write(dest / name, result)
                path.to_parquet(dest / name.replace(".json", ".parquet"), index=False)
            records.append((case, record, result))
    pairs = [r for r in records if r[2]]
    flat = (
        {
            k: float(np.mean([y["flat_start"][k] for _, _, y in pairs]))
            for k in ("cash", "fixed_stock", "fixed_market")
        }
        if pairs
        else {}
    )
    report = {
        "action": "NO_ACTION",
        "execution_allowed": False,
        "policy_sha256": PIN,
        "lock_sha256": fingerprint,
        "origins": len(records),
        "paired": len(pairs),
        "paired_issuers": len({c.cik for c, _, _ in pairs}),
        "distinct_signal_days": len({c.observed_on for c, _, _ in pairs}),
        "missing": dict(Counter(missing.values())),
        "strict": 0,
        "independent": 0,
        "flat_start_mean": flat,
        "alternatives": _aggregate(records),
        "limits": [
            "selected retrospective histories",
            "unverified inputs and incomplete quotes",
            "no executable market fill",
            "dependent observations",
            "no causal inference",
        ],
    }
    _write(dest / "missing.json", missing)
    _write(dest / "summary.json", report)
    return report


if __name__ == "__main__":
    operation = {"lock": lock, "score": score}[sys.argv[1]]
    print(json.dumps(operation(*map(Path, sys.argv[2:])), indent=2))
