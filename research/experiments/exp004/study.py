"""Open-to-open decomposition in dollars. Final partial session is unscored."""

from statsmodels.regression.linear_model import OLS
from pathlib import Path
import numpy as np
import pandas as pd
from research.experiments.exp003.replay import index_bars
from .ledger import Book, Window, breaches, KEYS


def summarize(df):
    nav = np.r_[100000.0, df.end_nav.to_numpy()]
    scored = df.iloc[:-1]
    exposed = scored[scored.gross > 0]
    calibration = []
    for low, high in [(0, 0.45), (0.45, 0.55), (0.55, 1.01)]:
        part = exposed[(exposed.p_up >= low) & (exposed.p_up < high)]
        if len(part):
            calibration.append(
                dict(
                    n=len(part),
                    mean_p=part.p_up.mean(),
                    frequency=(part.realized > 0).mean(),
                )
            )
    return dict(
        calibration=calibration,
        terminal=nav[-1],
        net=nav[-1] / nav[0] - 1,
        drawdown_open_marks_and_final_close=min(nav / np.maximum.accumulate(nav) - 1),
        mean_gross=df.gross.mean(),
        mean_joint=df.joint.mean(),
        fees=df.fee.sum(),
        turnover_usd=df.volume.sum(),
        daily_volatility=scored.realized.std() * np.sqrt(252),
        brier_exposed=(
            (exposed.p_up - (exposed.realized > 0).astype(float)) ** 2
        ).mean()
        if len(exposed)
        else None,
        brier_half=0.25 if len(exposed) else None,
        close_drawdown=min(
            np.r_[100000.0, df.close_nav]
            / np.maximum.accumulate(np.r_[100000.0, df.close_nav])
            - 1
        ),
        by_limit={
            k: {t: int(df[k].map(lambda x: t in x).sum()) for t in KEYS}
            for k in ("pre", "post", "intraday", "updated", "new_gap", "new_estimate")
        },
        forecast_mae=scored.error.abs().mean(),
        breach_counts={
            k: int(df[k].map(bool).sum())
            for k in ("pre", "post", "intraday", "updated", "new_gap", "new_estimate")
        },
        mean_exposure_by_asset=np.stack(df.w).mean(axis=0).tolist(),
    )


def decompose(df, ref):
    result = {}
    for k in ("market", "exposure", "selection", "cost"):
        result[k] = float((df[k] - ref[k]).sum())
    result["gap"] = df.end_nav.iloc[-1] - ref.end_nav.iloc[-1]
    if abs(sum(list(result.values())[:4]) - result["gap"]) > 1e-6:
        raise ArithmeticError("attribution mismatch")
    delta = df.end_nav.diff().fillna(df.end_nav - 100000) - ref.end_nav.diff().fillna(
        ref.end_nav - 100000
    )
    result.update(
        shortfall=-delta.clip(upper=0).sum(), advantage=delta.clip(lower=0).sum()
    )

    # Unit-capital decomposition excludes compounding. Mean exposure only
    # enters this descriptive identity, never the construction of plans.
    def components(f):
        basket = f.market / f.start
        effective = f.gross * f.post_nav / f.start
        level = effective.mean() * basket.mean()
        timing = ((effective - effective.mean()) * (basket - basket.mean())).mean()
        return np.array(
            [level, timing, (f.selection / f.start).mean(), (f.cost / f.start).mean()]
        )

    diff = components(df) - components(ref)
    spread = df.end_nav / df.start - ref.end_nav / ref.start
    np.testing.assert_allclose(diff.sum(), spread.mean(), atol=1e-12)
    fit = OLS(spread, np.ones((len(spread), 1))).fit(
        cov_type="HAC", cov_kwds={"maxlags": 5}
    )
    result["mean_daily_net_gap"] = spread.mean()
    result["hac95"] = fit.conf_int().iloc[0].tolist()
    result["daily_components"] = dict(
        zip(["exposure_level", "timing", "selection", "fees"], diff)
    )
    return result


def replay(prices, root, *, reserve=0.0):
    bars = {n: index_bars(f) for n, f in prices.items()}
    op = pd.DataFrame({s: b.Open for s, b in bars.items()})
    cl = pd.DataFrame({s: b.Close for s, b in bars.items()})
    if (
        not op.index.is_unique
        or not op.index.is_monotonic_increasing
        or not np.isfinite(op).all().all()
    ):
        raise ValueError("unaligned calendar")
    dates = cl.index
    r = cl.pct_change(fill_method=None).to_numpy()
    oo = op.pct_change(fill_method=None).to_numpy()
    opens, closes = op.to_numpy(), cl.to_numpy()
    rows = []
    books = {}
    previous = {}
    eligible = None
    for t in range(dates.get_loc("2022-12-30"), len(dates) - 1):
        window = Window(r[t - 125 : t + 1])
        if dates[t].month != dates[t + 1].month:
            signal = closes[t] / closes[t - 126] - 1
            signal_es = window.individual.copy()
            eligible = (signal > 0) & (window.individual <= 0.06)
            signal_at = dates[t].date().isoformat()
        plans = window.plans(eligible, reserve=reserve)
        opening = opens[t + 1]
        final = t + 2 == len(dates)
        end = closes[t + 1] if final else opens[t + 2]
        updated = Window(r[t - 124 : t + 2])
        for name, target in plans.items():
            account = books.setdefault(name, Book())
            start, old = account.mark(opening)
            pre = breaches(window.risk(old))
            post, w, volume, fee = account.reset(opening, target, window)
            metrics = window.risk(w)
            # Empirical gross return distribution estimated using known opens.
            hist = oo[t - 125 : t + 1] @ target
            p = float(np.mean(hist > 0))
            q = np.quantile(hist, [0.05, 0.5, 0.95])
            closing, cw = account.mark(closes[t + 1])
            intraday = breaches(window.risk(cw))
            revised = breaches(updated.risk(cw))
            gap = sorted(set(pre) - set(previous.get(name, [])))
            previous[name] = revised
            end_nav, _ = account.mark(end)
            ret = end / opening - 1
            market = start * ret.mean()
            exposure = (post * w.sum() - start) * ret.mean()
            selection = post * w @ (ret - ret.mean())
            if abs(end_nav - start - market - exposure - selection + fee) > 1e-7:
                raise ArithmeticError("cash reconciliation")
            rows.append(
                dict(
                    name=name,
                    signal_at=signal_at,
                    asof=str(dates[t].date()),
                    session=str(dates[t + 1].date()),
                    signal=signal.tolist(),
                    individual_es=window.individual.tolist(),
                    eligible=eligible.tolist(),
                    alternatives={k: x.tolist() for k, x in plans.items()},
                    target=target.tolist(),
                    w=w.tolist(),
                    pre_w=old.tolist(),
                    close_w=cw.tolist(),
                    units=account.units.tolist(),
                    cash=account.cash,
                    start=start,
                    post_nav=post,
                    close_nav=closing,
                    end_nav=end_nav,
                    pre=pre,
                    pre_risk=dict(zip(KEYS, window.risk(old))),
                    intraday_risk=dict(zip(KEYS, window.risk(cw))),
                    updated_risk=dict(zip(KEYS, updated.risk(cw))),
                    signal_es=signal_es.tolist(),
                    post=breaches(metrics),
                    new_gap=gap,
                    intraday=intraday,
                    updated=revised,
                    new_estimate=sorted(set(revised) - set(intraday)),
                    review="reset next open"
                    if revised and not final
                    else "end"
                    if final
                    else "scheduled",
                    decision="historical counterfactual only",
                    rule=name,
                    **dict(zip(KEYS, metrics)),
                    volume=volume,
                    fee=fee,
                    market=market,
                    exposure=exposure,
                    selection=selection,
                    cost=-fee,
                    p_up=p,
                    quantiles=q.tolist(),
                    forecast=hist.mean(),
                    realized=ret @ w,
                    error=None if final else ret @ w - hist.mean(),
                    scored=not final,
                )
            )
    df = pd.DataFrame(rows)
    df.to_json(
        Path(root) / "decisions.jsonl",
        orient="records",
        lines=True,
        double_precision=15,
    )
    frames = dict(tuple(df.groupby("name")))
    results = {name: summarize(f) for name, f in frames.items()}
    pairs = {}
    for a, b in [
        ("active", "fixed_capped"),
        ("gross_active", "gross_basket"),
        ("joint_active", "joint_basket"),
    ]:
        f, h = [frames[x].reset_index(drop=True) for x in (a, b)]
        pairs[a] = decompose(f, h)
        if "_" in a:
            key = a.split("_")[0]
            pairs[a]["max_matching_error"] = float(abs(f[key] - h[key]).max())
    return dict(days=len(frames["active"]), models=results, comparisons=pairs)
