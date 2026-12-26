"""Retrospective binary forecasts. No market provider or execution dependency."""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

from .evaluation import _hac
from .feature_study import design

STOCK = ("nonloss", "beat_spy", "loss_gt_10pct")
VOL = ["v21", "v126"]
REL = ["relative5", "relative21", "relative126"]
INDEX = ["spy_r21", "spy_r126", "spy_v21", "spy_v126"]


def tasks(panel, market, h, days, *, index=False):
    """Separate the market observation from individual issuer observations."""
    target = f"y{h}"
    panel = market.copy() if index else panel.copy()
    tape = market.set_index("i")
    for key in ("r5", "r21", "r126", "v21", "v126", target):
        panel["spy_" + key] = panel.i.map(tape[key])
    for n in (5, 21, 126):
        panel[f"relative{n}"] = panel[f"r{n}"] - panel[f"spy_r{n}"]
    frame = panel.loc[panel.i+1+h < len(days)].copy()
    frame["origin"] = days.take(frame.i)
    frame["start"] = days.take(frame.i+1)
    frame["end"] = days.take(frame.i+1+h)
    if frame.duplicated(["ticker", "origin"]).any() or not np.isfinite(frame["spy_"+target]).all():
        raise ValueError("invalid origin or benchmark")
    if index:
        frame["test"] = True
        frame["market"] = frame[target].ge(0).astype(float)
    else:
        if frame.groupby("ticker").test.nunique().max() != 1 or frame.test.isna().any():
            raise ValueError("mixed issuer roles")
        y = frame[target]
        if np.isinf(y).any() or (y < -1).any():
            raise ValueError("invalid outcome")
        for name, result in zip(STOCK, (y >= 0, y > frame["spy_"+target], y < -.1), strict=True):
            frame[name] = result.astype(float).where(y.notna())
    return frame.reset_index(drop=True)


def binary(train, test, outcome, weight):
    """Fit sklearn's default L2 logit. Escalate convergence failures."""
    from sklearn.exceptions import ConvergenceWarning
    from sklearn.linear_model import LogisticRegression

    if np.unique(outcome).size != 2:
        raise ValueError("single-class training set")
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        model = LogisticRegression(solver="lbfgs", max_iter=400, tol=1e-8)
        model.fit(train, outcome, sample_weight=weight)
    p = model.predict_proba(test)[:, 1]
    if not (np.isfinite(p) & (p > 0) & (p < 1)).all():
        raise ValueError("invalid probability")
    return p


def forecast(frame, h, years=range(2020, 2027), *, index=False):
    """Annual refit with an end-date embargo and no training on held-out names."""
    names = ("market",) if index else STOCK
    groups = {"full": INDEX} if index else {
        "volatility": VOL, "relative": VOL + REL, "full": VOL + REL + INDEX}
    cols = groups["full"]
    if not np.isfinite(frame[cols].to_numpy()).all():
        raise ValueError("nonfinite feature")
    folds, output = [], []
    for year in years:
        begin, stop = f"{year}-01-01", f"{year+1}-01-01"
        test = frame[frame.test & (frame.origin >= begin) & (frame.origin < stop)]
        if test.empty:
            continue
        available = (frame.end < begin) & frame[names[0]].notna()
        train = frame[available if index else available & ~frame.test]
        if train.empty or not train[list(names)].notna().all().all():
            raise ValueError("missing training observations")
        sizes = train.groupby("origin").i.transform("size").to_numpy()
        weight = min(1., 21/h)/sizes
        a, b = design(train[cols].to_numpy(), test[cols].to_numpy(), weight)
        folds.append(dict(year=year, trained_through=train.end.max(), rows=len(train),
                          issuers=train.ticker.nunique(), origins=train.i.nunique(),
                          test_rows=len(test)))
        for name in names:
            y = train[name].to_numpy()
            pred = test[["i", "origin", "start", "end", "ticker"]].copy()
            pred["task"] = name
            pred["history"] = np.average(y, weights=weight)
            for label, keys in groups.items():
                pos = [cols.index(key) for key in keys]
                pred[label] = binary(a[:, pos], b[:, pos], y, weight)
            # Keep missing targets as such. Never condition forecasts on maturity quality.
            pred["actual"] = test[name]
            output.append(pred)
    if not output:
        raise ValueError("no evaluation dates")
    return pd.concat(output, ignore_index=True), folds


def _comparison(frame, model, reference, h):
    y, p, base = frame.actual, frame[model], frame[reference]
    loss, ref = (p-y)**2, (base-y)**2
    # For each missing label the Brier differential is affine in the
    # binary outcome, so its extrema are attained at zero and one.
    at_zero, at_one = base**2-p**2, (base-1)**2-(p-1)**2
    scores = pd.DataFrame(dict(
        loss=loss, ref=ref, log=-(y*np.log(p)+(1-y)*np.log1p(-p)),
        ref_log=-(y*np.log(base)+(1-y)*np.log1p(-base)),
        forecast=p.where(y.notna()), observed=y, gap=ref-loss,
        low=(ref-loss).fillna(np.minimum(at_zero, at_one)),
        high=(ref-loss).fillna(np.maximum(at_zero, at_one))))
    daily = scores.groupby(frame.i).mean()
    if daily.gap.isna().any():
        raise ValueError("no observed outcome on a signal date")
    # Anchor to the signal grid. A missing stock does not move other origins.
    keep, last = [], -h
    for i in daily.index:
        if i >= last+h:
            keep.append(float(daily.loc[i, "gap"]))
            last = i
    s = daily.mean()
    annual = scores.groupby(frame.origin).gap.mean()
    annual = annual.groupby(annual.index.str[:4]).mean()
    return dict(reference=reference, brier=s.loss, baseline=s.ref, skill=s.gap/s.ref if s.ref else None,
                log_loss=s.log, baseline_log_loss=s.ref_log, forecast=s.forecast, observed=s.observed,
                nonoverlap=_hac(keep), annual_improvement=annual.to_dict(),
                missing_bounds=[s.low, s.high])


def _quintiles(frame):
    # Rank before inspecting outcomes. Preserve ties and print missing counts.
    ranks = frame.groupby("i").full.rank(method="average", pct=True)
    table = []
    for q in range(5):
        part = frame[(ranks > q/5) & (ranks <= (q+1)/5)]
        actual = part.dropna(subset=["actual"])
        means = actual.groupby("i")[["full", "actual"]].mean()
        if not means.empty:
            table.append(dict(quintile=q+1, rows=len(part), scored=len(actual),
                              forecast=means.full.mean(), observed=means.actual.mean()))
    return table


def summarize(frame, h):
    result = {}
    for name, part in frame.groupby("task"):
        pairs = {"full": ("full", "history")}
        if name != "market":
            pairs.update(volatility=("volatility", "history"), relative=("relative", "history"),
                         add_relative=("relative", "volatility"), add_market=("full", "relative"))
        observed = part[part.actual.notna()]
        comparisons = {k: _comparison(part, p, ref, h) for k, (p, ref) in pairs.items()}
        result[name] = dict(issuers=observed.ticker.nunique(), forecasts=len(part),
                            scored=len(observed), dates=part.i.nunique(),
                            first=part.origin.min(), last=part.origin.max(), end=part.end.max(),
                            quintiles=_quintiles(part) if name != "market" else [],
                            comparisons=comparisons)
    return result


def recalibration(frame, issuer_ids, years=range(2022, 2027)):
    """Secondary 21-session diagnostic confined to the original test issuers."""
    from hashlib import sha256
    from scipy.special import logit

    stock = frame[frame.task.isin(STOCK)].copy()
    keys = stock.ticker.map(issuer_ids)
    if keys.isna().any() or not keys.str.fullmatch("[0-9]{10}").all():
        raise ValueError("missing test identity")
    parts = {k: sha256(k.encode("ascii")).digest()[:2] for k in keys.unique()}
    if not all(b[0] & 1 for b in parts.values()):
        raise ValueError("training issuer in calibration")
    stock["evaluate"] = keys.map({k: bool(b[1] & 1) for k, b in parts.items()})
    report = {}
    for task, group in stock.groupby("task"):
        forecasts = []
        for year in years:
            begin, stop = f"{year}-01-01", f"{year+1}-01-01"
            past = group[(~group.evaluate) & (group.end < begin) & group.actual.notna()]
            test = group[group.evaluate & (group.origin >= begin) & (group.origin < stop)].copy()
            if past.empty or test.empty:
                raise ValueError("incomplete calibration fold")
            weight = 1 / past.groupby("i").ticker.transform("size").to_numpy()
            test["recent"] = np.average(past.actual, weights=weight)
            test["calibrated"] = binary(logit(past[["full"]].to_numpy()),
                                        logit(test[["full"]].to_numpy()),
                                        past.actual.to_numpy(), weight)
            forecasts.append(test)
        paired = pd.concat(forecasts, ignore_index=True)
        scored = paired[paired.actual.notna()]
        report[task] = dict(issuers=scored.ticker.nunique(), dates=scored.i.nunique(),
                            forecasts=len(paired), scored=len(scored),
                            comparisons={ref: _comparison(paired, "calibrated", ref, 21)
                                         for ref in ("full", "history", "recent")})
    return report
