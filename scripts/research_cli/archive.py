"""Read sealed cases before opening any outcomes. No refits, orders or new seals."""
from collections import Counter
from pathlib import Path
import shutil
import subprocess
import sys
import math

import numpy as np
import pandas as pd

from company import interval
from inputs import DOCS, check, worker
from judgment import ACTIONS, judge
from panel import session_index
from research.decision.historical import _outcomes, _policy
from research.decision.review import Case, compare

GROUPS = (
    ("origin", "lock", "score"), ("extension", "extra_lock", "extended_score"),
    ("pool", "pool_lock", "pool_score"), ("tier1", "tier1_lock", "close_tier1"),
    ("tier2", "tier2_lock", "close_tier2"),
)


def sealed(inputs, date=None):
    seen = set()
    for group, prefix, score in GROUPS:
        lock = worker.read(DOCS / (group + "-lock.json"))
        for year, meta in lock["years"].items():
            if date and date[:4] != year:
                continue
            folder = inputs.checkpoint(prefix + year)
            manifest = folder / "result.json"
            check(worker.digest(manifest) == meta["sha256"], "Altered seal list: " + prefix + year)
            rows = worker.read(manifest)["manifest"]
            check(len(rows) == meta["origins"], "Incomplete seal list")
            for row in rows:
                path = folder / row["file"]
                check(worker.digest(path) == row["sha256"], "Changed case")
                item = worker.read(path)
                case = Case.model_validate(item["case"])
                key = (case.cik, case.observed_on)
                check(key not in seen, "Duplicate sealed origin")
                seen.add(key)
                if not date or case.observed_on == date:
                    yield score, key, case, item


def find(inputs, ticker, date):
    matches = [(group, case, item) for group, _, case, item in sealed(inputs, date)
               if item["ticker"] == ticker]
    check(len(matches) == 1, "No unique sealed case for ticker and date")
    group, case, item = matches[0]
    actual = compare(case, item["record"]["evidence"])
    check(actual == item["record"], "Comparison differs from immutable record")
    return group, case, dict(ticker=ticker, observed_on=date, record=actual, estimate=item["estimate"],
                budgets=case.budgets, opening=case.current, price=case.price, seal_match=True,
                judgment=judge(actual, case.probability_radius))


def replay(inputs, ticker, date):
    return find(inputs, ticker, date)[2]


def evaluate_one(inputs, ticker, date):
    group, case, result = find(inputs, ticker, date)
    folder = inputs.checkpoint(group)
    for exclusion in worker.read(folder / "missing.json"):
        if (exclusion["cik"], exclusion["day"]) == (case.cik, date):
            result["withheld"] = exclusion["reason"]
            return result
    path = pd.read_parquet(folder / "paths.parquet",
                           filters=[("cik", "=", case.cik), ("origin", "=", date)])
    saved = pd.read_parquet(folder / "actions.parquet",
                            filters=[("cik", "=", case.cik), ("day", "=", date)]).set_index("action")
    check(len(saved) == 6 and saved.index.is_unique, "Incomplete action ledger")
    record = result["record"]
    outcomes = evaluate(case, record, path, session_index(), _policy())
    arms = {}
    for arm in ACTIONS:
        actual = outcomes[arm]["net"]
        check(abs(actual - saved.loc[arm, "net"]) < 1e-11, "Unreconciled realized return")
        forecast = record["alternatives"][arm]["expected_return"]
        arms[arm] = dict(forecast=forecast, net=actual, error=actual-forecast,
                         versus_wait=actual-outcomes["wait"]["net"],
                         miss_days=outcomes[arm]["stock_budget_miss_days"],
                         vetoed=bool(record["alternatives"][arm]["hard_vetoes"]))
    result["realized"] = arms
    return result


def evaluate(case, record, path, idx, policy):
    i = idx.get_loc(pd.Timestamp(case.observed_on))
    days = idx[i+2:i+23]
    check(len(path) == 21 and str(idx[i+1].date()) == case.as_of
          and str(days[-1].date()) == case.horizon_end
          and pd.DatetimeIndex(path.day).as_unit("ns").equals(days.as_unit("ns"))
          and np.isfinite(path[["stock", "market", "cash"]]).all().all(),
          "Incomplete or shifted post-decision path")
    return _outcomes(case, record, path.assign(verified_day=False), policy)["outcomes"]


def summarize(rows):
    # Give each origin date the same weight. Do not treat same-day firms as independent.
    dates = rows.groupby("day", sort=True)[["net", "wait_net", "market_net"]].mean()
    diff = dates.net - dates.wait_net
    return dict(n=len(rows), dates=len(dates), net=dates.net.mean(),
                versus_market=(dates.net - dates.market_net).mean(),
                versus_wait=interval(diff.to_numpy(), 1) if len(diff) >= 3 else None,
                loss_fraction=float((rows.net < 0).mean()), hard_vetoes=int(rows.veto.sum()))


def independent_r(table, script):
    binary = Path(sys.executable).with_name("Rscript")
    exe = str(binary) if binary.is_file() else shutil.which("Rscript")
    check(exe, "Missing Rscript for independent validation")
    run = subprocess.run([exe, "--vanilla", str(script)],
                         input=table.to_csv(index=False), text=True,
                         capture_output=True, timeout=60)
    check(run.returncode == 0, "Independent R reconciliation failed")
    return run.stdout


def verify_r(rows, result):
    response = independent_r(pd.DataFrame(rows), Path(__file__).with_name("verify.R"))
    count, means, selected = response.split()
    check(int(count) == result["actions"] and int(selected) == result["conditional"]["n"]
          and abs(float(means) - result["conditional"]["versus_wait"]["mean"]) < 1e-11,
          "R and Python disagree on paired outcomes")
    return "VERIFIED"


def backtest(inputs, verify=False):
    # Evaluate the new preference out of the sealed inputs alone before reading labels.
    decisions, audit = {}, []
    for group, key, case, item in sealed(inputs):
        record = item["record"]
        check(record["execution_allowed"] is False, "Unexpected execution permission")
        decisions[key] = (group, case, record, judge(record, case.probability_radius))
    idx, policy = session_index(), _policy()
    rows, preferred, states, missing = [], [], Counter(), Counter()
    seen, compliant, misses, max_error = set(), 0, 0, 0.
    for _, _, name in GROUPS:
        folder = inputs.checkpoint(name)
        for row in worker.read(folder / "missing.json"):
            key = (row["cik"], row["day"])
            check(key not in seen and decisions[key][0] == name, "Inconsistent exclusion")
            seen.add(key)
            missing[row["reason"]] += 1
        actions = pd.read_parquet(folder / "actions.parquet").set_index(["cik", "day", "action"])
        check(actions.index.is_unique, "Repeated action")
        count = 0
        paths = pd.read_parquet(folder / "paths.parquet")
        for key, path in paths.groupby(["cik", "origin"]):
            group, case, record, opinion = decisions[key]
            check(key not in seen and group == name, "Inconsistent cohort")
            seen.add(key)
            outcomes = evaluate(case, record, path, idx, policy)
            states[opinion["state"]] += 1
            for arm in ACTIONS:
                plan = record["alternatives"][arm]
                saved = actions.loc[(*key, arm)]
                outcome = outcomes[arm]
                error = abs(outcome["net"] - saved.net)
                max_error = max(max_error, error)
                check(error < 1e-11 and saved.end == case.horizon_end
                      and math.isclose(plan["expected_return"], saved.expected, abs_tol=1e-12)
                      and bool(outcome["stock_budget_miss_days"]) == saved.miss,
                      "Outcome, forecast or budget reconciliation failed")
                if arm == "hold" and not plan["budget_counts"]["hard_breaches"]:
                    compliant += 1
                    misses += int(saved.miss)
                row = dict(cik=key[0], day=key[1], arm=arm, net=outcome["net"],
                           wait_net=outcomes["wait"]["net"], market_net=outcomes["market"]["net"],
                           veto=bool(plan["hard_vetoes"]))
                rows.append(row)
                count += 1
                chosen = arm in opinion.get("preference", [])
                if verify:
                    check(len(case.scenarios) == 6 and case.probability_radius == 1/6
                          and all(x.probability == 1/6 for x in case.scenarios),
                          "R verifier requires the sealed equal-weight protocol")
                    audit.append(dict(case_id=len(seen), day=key[1], arm=arm, chosen=int(chosen),
                                      eligible=int(not row["veto"]), utility=saved.utility, net=saved.net,
                                      stock=saved.stock, market=saved.market, cash=saved.cash,
                                      equity=saved.stock_weight, index_weight=saved.market_weight,
                                      cost=saved.cost, **plan["scenario_returns"]))
                if chosen and arm == opinion["preference"][0]:
                    preferred.append(row)
        check(count == len(actions), "Unmatched action ledger")
    check(seen == set(decisions), "Unaccounted origin")
    df = pd.DataFrame(rows)
    events = worker.read(inputs.checkpoint("event_details") / "result.json")
    result = dict(sealed=len(decisions), observed=len(rows)//6, missing=dict(missing),
                issuers=df.cik.nunique(), dates=df.day.nunique(), actions=len(rows),
                start=df.day.min(), end=df.day.max(), max_net_error=max_error,
                compliant_holds=compliant, budget_misses=misses, event_details=events["breaches"],
                states=dict(states), preferences=dict(Counter(r["arm"] for r in preferred)),
                conditional=summarize(pd.DataFrame(preferred)) if preferred else None,
                by_action={k: summarize(g) for k, g in df.groupby("arm")})
    if verify:
        result["r_check"] = verify_r(audit, result)
    return result
