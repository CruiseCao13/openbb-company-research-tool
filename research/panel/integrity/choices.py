"""One-period risk counterfactuals using stored, unchanged first choices."""

import numpy as np
import pandas as pd
from ..statistics import hac

BUDGET = 0.005
CAP = 0.25


def bounded(loss):
    loss = np.asarray(loss, dtype=float)
    return np.minimum(
        CAP,
        np.divide(
            BUDGET, loss, where=np.isfinite(loss) & (loss > 0), out=np.zeros_like(loss)
        ),
    )


def match(weight, stock_sd, market_sd):
    if not (
        np.isfinite(stock_sd).all()
        and np.isfinite(market_sd).all()
        and (stock_sd > 0).all()
        and (market_sd > 0).all()
    ):
        raise ValueError("bad risk match")
    result = weight * stock_sd / market_sd
    return np.where(result <= 1, result, np.nan)


def paired(v):
    d = v.dropna()
    if not len(d):
        return {"months": 0}
    ans = dict(months=len(d), mean_net_difference=d.mean(), better=int((d > 0).sum()))
    if len(d) >= 12:
        ans.update(hac(d.index, d.to_numpy(), 6))
    return ans


def run(db, ledger, predictions, x, out):
    first = ledger[ledger.option.eq("first_pick")].copy()
    if not first.gate.eq("NO_ACTION").all() or first.day.duplicated().any():
        raise ValueError("prior ledger")
    keys = ["security_id", "day"]
    u = (
        first[keys]
        .merge(predictions, on=keys, validate="one_to_one")
        .merge(
            x[keys + ["vol", "r1", "market1", "cash1", "loss"]],
            on=keys,
            validate="one_to_one",
        )
    )
    if not np.allclose(u.loss, u.actual, equal_nan=True):
        raise ValueError("outcome mismatch")
    ff = (
        db.sql('select date, "Mkt-RF"+RF as r from ff_ff5_daily order by date')
        .df()
        .set_index("date")
    )
    u = u.set_index("day").sort_index()
    u["index_sd"] = ff.r.rolling(20).std()
    base = bounded(u.base)
    plus = bounded(u.plus)
    w_match = match(plus, u.vol, u.index_sd)
    options = {
        "active": (1.0, u.r1),
        "market": (1.0, u.market1),
        "cash": (0.0, u.cash1),
        "cap_only": (CAP, u.r1),
        "controls": (base, u.r1),
        "bounded": (plus, u.r1),
        "same_gross": (plus, u.market1),
        "same_volatility": (w_match, u.market1),
    }
    stats = dict(
        previous_origins=len(first),
        matched_origins=len(u),
        bad_predictions=int((u.plus <= 0).sum()),
        unmatchable_volatility=int(np.isnan(w_match).sum()),
        assumed_costs_bp={},
        risk_budget=BUDGET,
        realized_stock_day_breaches={},
    )
    for label, w in (("controls", base), ("bounded", plus), ("cap_only", CAP)):
        exposure = w * u.loss
        stats["realized_stock_day_breaches"][label] = dict(
            observed=int(exposure.count()),
            above=int((exposure > BUDGET).sum()),
            mean_excess=exposure.sub(BUDGET).clip(lower=0).mean(),
        )
    history = []
    for fee in [0, 10, 25]:
        net = pd.DataFrame(index=u.index)
        metrics = {}
        for name, (weight, ret) in options.items():
            w = pd.Series(weight, index=u.index)
            net[name] = (w * ret + (1 - w) * u.cash1 - 2 * fee * w / 1e4).where(
                w.ne(0), u.cash1
            )
            diff = net[name] - u.cash1
            metrics[name] = dict(
                n=int(diff.count()),
                mean_exposure=w.mean(),
                mean_net=net[name].mean(),
                loss_vs_cash=diff.mul(-1).clip(lower=0).mean(),
                missed_if_wait=diff.clip(lower=0).mean(),
            )
            history.append(
                pd.DataFrame(
                    dict(
                        option=name,
                        fee_bp=fee,
                        exposure=w,
                        net=net[name],
                        vs_cash=diff,
                        stock_id=u.security_id
                        if name in ("active", "cap_only", "controls", "bounded")
                        else "",
                        gate="NO_ACTION",
                    ),
                    index=u.index,
                )
            )
        stats["assumed_costs_bp"][str(fee)] = dict(
            options=metrics,
            comparisons={
                k: paired(net.bounded - net[k])
                for k in ["controls", "same_gross", "same_volatility", "market", "cash"]
            },
        )
    pd.concat(history).reset_index().to_csv(out / "action_evaluation.csv", index=False)
    return stats
