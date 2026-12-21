"""Secondary historical action comparisons, with no trade or position interface."""

import numpy as np
import pandas as pd
from .statistics import CONTROLS, SPECS, ranked, folds, design
from .risk import FEE


def summarize_options(log):
    stats = {}
    for option, part in log.groupby("option"):
        paired = part.dropna(subset=["realized"])
        stats[option] = dict(attempts=len(part), resolved=len(paired))
        if not paired.empty:
            stats[option].update(
                mean_net=paired.realized.mean(),
                mean_vs_cash=(paired.realized - paired.cash1).mean(),
                observed_negative=int((paired.realized < 0).sum()),
                avg_forecast_error=(paired.estimate - paired.realized).mean(),
            )
    if log.empty:
        return stats
    complete = log.pivot(index="day", columns="option", values="realized").dropna()
    stats["complete_sets"] = len(complete)
    if len(complete):
        stats["mean_best_minus_cash"] = float(
            (complete.max(axis=1) - complete.cash).mean()
        )
        stats["mean_shortfall_first_vs_cash"] = float(
            (complete.cash - complete.first_pick).clip(lower=0).mean()
        )
        stats["mean_first_vs_market"] = float(
            (complete.first_pick - complete.market).mean()
        )
    return stats


def compare(x, ff, out):
    signals = [v[0] for v in SPECS.values()]
    u = ranked(x, signals)
    flags = ["absent_" + s for s in signals]
    u[flags] = u[signals].isna().astype(float)
    u[signals] = u[signals].fillna(0.0)
    rows = []
    for year, train, test in folds(u, "excess1", 1):
        a, b = design(train, test, CONTROLS + signals + flags)
        y = train.excess1.to_numpy()
        beta = np.linalg.lstsq(a, y, rcond=None)[0]
        test = test.assign(prediction=b @ beta)
        # Data from the forecast year never enter opportunity or risk estimates.
        ref = ff[ff.index.year < year]
        mkt = ref["Mkt-RF"] + ref.RF
        errors = pd.Series(y - a @ beta, index=train.index)
        err = errors + train.market1 - mkt.mean()
        for day, g in test.groupby("day"):
            best = g.sort_values(
                ["prediction", "security_id"], ascending=[False, True]
            ).iloc[:2]
            if len(best) != 2:
                continue
            for option, i, weight in [
                ("first_pick", 0, 1.0),
                ("other_stock", 1, 1.0),
                ("half_risk", 0, 0.5),
                ("market", 0, 1.0),
                ("cash", 0, 0.0),
            ]:
                row = best.iloc[i]
                stock = option not in ["market", "cash"]
                fee = 2 * FEE * weight
                actual = row.r1 if stock else row.market1
                estimate = mkt.mean() + (row.prediction if stock else 0.0)
                realized = weight * actual + (1 - weight) * row.cash1 - fee
                pred = weight * estimate + (1 - weight) * ref.RF.mean() - fee
                resid = (
                    (weight * err + (1 - weight) * (train.cash1 - ref.RF.mean()))
                    if stock
                    else (
                        (mkt - mkt.mean())
                        if option == "market"
                        else (ref.RF - ref.RF.mean())
                    )
                )
                q = np.quantile(resid, [0.05, 0.95])
                evidence = (
                    {
                        key: row[key]
                        for key in (
                            CONTROLS
                            + signals
                            + flags
                            + ["security_id", "accession", "holder_ref"]
                        )
                    }
                    if stock
                    else {}
                )
                rows.append(
                    dict(
                        day=day,
                        option=option,
                        **evidence,
                        candidates=len(g),
                        source_end=str(ref.index.max()),
                        train_end=train.day.max(),
                        fee=fee,
                        estimate=pred,
                        training_low=pred + q[0],
                        training_high=pred + q[1],
                        training_sd=resid.std(),
                        realized=realized,
                        cash1=row.cash1,
                        error=pred - realized,
                        gate="NO_ACTION",
                        reason="identity and price lineage unresolved, no validated edge",
                    )
                )
    log = pd.DataFrame(rows)
    if log.empty:
        return dict(complete_sets=0)
    log["vs_cash"] = log.realized - log.cash1
    log["opportunity_gap"] = (
        log.groupby("day").realized.transform("max") - log.realized
    ).where(log.groupby("day").realized.transform("count") == 5)
    log.to_csv(out / "decision_log.csv", index=False)
    return summarize_options(log)
