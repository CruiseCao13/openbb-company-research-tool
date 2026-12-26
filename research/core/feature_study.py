"""Offline, annual expanding-window ablations on matured 21-session outcomes."""
from __future__ import annotations

from collections import Counter
from math import isfinite, log, prod
from statistics import median, stdev

import numpy as np

from .evaluation import _score, evaluate, expanding_reference, shrink

BLOCKS = {
    "market": ("market_return", "market_vol"),
    "volatility": ("vol21", "vol63"),
    "accounting": ("fundamental",),
    "value": ("valuation",),
}


def market_inputs(company, market, i):
    """Daily gross returns up to and including the signal, excluding future marks."""
    a, b = company[i-62:i+1], market[i-62:i+1]
    if i < 63 or len(a) != 63 or len(b) != 63 or any(
            x is None or x <= 0 or not isfinite(x) for x in (*a, *b)):
        raise ValueError("bad_window")

    def vol(path):
        scale = stdev(map(log, path))
        if scale <= 0:
            raise ValueError("constant_window")
        return log(scale)

    return dict(market_return=prod(b)-1, market_vol=vol(b), vol21=vol(a[-21:]), vol63=vol(a))


def direction_anchor(reference, predicted):
    """Preserve the reference sign mass while varying conditional severity."""
    values = []
    for i in (0, 2):
        q, p = reference[i:i+2], predicted[i:i+2]
        total = sum(q)
        first = total * (p[0]/sum(p))
        values.extend((first, total-first))
    return values


def split_year(rows, year):
    start, stop = f"{year}-01-01", f"{year+1}-01-01"
    return ([i for i, r in enumerate(rows) if r["end"] < start],
            [i for i, r in enumerate(rows) if start <= r["origin"] < stop])


def weight_dates(dates):
    counts = Counter(dates)
    return np.array([1/(21*counts[d]) for d in dates])


def design(train, test, weights):
    """Apply a fixed scale from training only. Drop constant feature effects."""
    center = np.average(train, weights=weights, axis=0)
    scale = np.sqrt(np.average((train-center)**2, weights=weights, axis=0))
    safe = np.where(scale > 1e-12, scale, 1.)
    def transform(x):
        return np.where(scale > 1e-12, np.clip((x-center)/safe, -5., 5.), 0.)
    return transform(train), transform(test)


def fit_predict(train, y, weights, test):
    """Penalized log likelihood with analytic gradient and smoothed intercept."""
    from scipy.optimize import minimize
    from scipy.special import log_softmax, softmax

    if not np.all(train[:, 0] == 1) or not np.all(test[:, 0] == 1):
        raise ValueError("first_column_must_be_intercept")
    if not np.all(np.isfinite(train)) or not np.all(np.isfinite(test)) or not np.all(weights > 0):
        raise ValueError("invalid_design")
    target = np.eye(4)[y]
    def objective(flat):
        coef = flat.reshape(-1, 4)
        lp = log_softmax(train @ coef, axis=1)
        intercept = log_softmax(coef[0])
        loss = -(weights[:, None]*target*lp).sum() - .5*intercept.sum() + .5*(coef[1:]**2).sum()
        grad = train.T @ ((np.exp(lp)-target)*weights[:, None])
        grad[0] += 2*np.exp(intercept)-.5
        grad[1:] += coef[1:]
        return loss, grad.ravel()

    result = minimize(objective, np.zeros(train.shape[1]*4), method="L-BFGS-B", jac=True,
                      options={"maxiter": 300, "ftol": 1e-12, "gtol": 1e-8})
    if not result.success or not np.isfinite(result.fun):
        raise ValueError("fit_failed")
    return softmax(test @ result.x.reshape(-1, 4), axis=1)


def _periods(rows):
    end, n = "", 0
    for row in rows:
        if row["start"] >= end:
            end, n = row["end"], n+1
    return n


def forecast(rows, tickers, *, financials, years=range(2020, 2027)):
    """Rows are prefiltered for one matched cohort. No outcome is a covariate."""
    groups = tuple(BLOCKS) if financials else ("market", "volatility")
    specs = {"issuer": (), "market": ("market",), "volatility": ("volatility",),
             "prices": ("market", "volatility")}
    if financials:
        specs["full"] = groups
        for key in groups:
            specs["omit_"+key] = tuple(g for g in groups if g != key)
    columns = [c for key in groups for c in BLOCKS[key]]
    ordered = sorted(rows, key=lambda r: (r["origin"], r["ticker"]))
    if len(set(tickers)) != len(tickers) or any(
            r["ticker"] not in tickers or not r["origin"] < r["start"] < r["end"] for r in ordered):
        raise ValueError("wrong_universe_or_dates")
    if len({(r["origin"], r["ticker"]) for r in ordered}) != len(ordered):
        raise ValueError("duplicate_row")
    if any(type(r["realized_return"]) not in (int, float) or not isfinite(r["realized_return"])
           or r["realized_return"] < -1 for r in ordered):
        raise ValueError("invalid_return")
    if financials and any(not r.get("filed") or r["filed"] >= r["origin"] for r in ordered):
        raise ValueError("unavailable_filing")
    # A secondary expanding baseline uses only rows eligible in this cohort.
    cohort = expanding_reference([dict(r, references={}) for r in ordered]) if financials else None
    issuer = np.array([[1.] + [float(r["ticker"] == t) for t in tickers] for r in ordered])
    raw = np.array([[r[c] for c in columns] for r in ordered], dtype=float)
    if not np.isfinite(raw).all():
        raise ValueError("missing_feature")
    predictions, folds = [], []
    for year in years:
        train, test = split_year(ordered, year)
        periods = _periods(ordered[i] for i in train)
        audit = dict(year=year, train_rows=len(train), train_periods=periods, test_rows=len(test),
                     last_train_end=max((ordered[i]["end"] for i in train), default=None))
        folds.append(audit)
        if not test or periods < 63:
            audit["status"] = "SKIPPED"
            continue
        audit["status"] = "FIT"
        weights = weight_dates([ordered[i]["origin"] for i in train])
        labels = np.searchsorted([-.1, 0., .1],
                                 [round(ordered[i]["realized_return"], 12) for i in train], side="right")
        x, z = design(raw[train], raw[test], weights)
        fits = {}
        for name, blocks in specs.items():
            keep = [columns.index(c) for key in blocks for c in BLOCKS[key]]
            fits[name] = fit_predict(np.column_stack((issuer[train], x[:, keep])), labels, weights,
                                     np.column_stack((issuer[test], z[:, keep])))
        for j, idx in enumerate(test):
            row = ordered[idx]
            refs = row["references"]
            forecasts = dict(climate=refs["past_frequency"], primary6=row["probabilities"],
                             shrink18=shrink(refs))
            if cohort is not None:
                forecasts["cohort"] = cohort[idx]["references"]["past_frequency"]
            forecasts.update({k: v[j].tolist() for k, v in fits.items()})
            forecasts["severity"] = direction_anchor(forecasts["climate"],
                                                      forecasts["full" if financials else "prices"])
            predictions.append(dict(origin=row["origin"], start=row["start"], end=row["end"],
                                    ticker=row["ticker"], realized_return=row["realized_return"],
                                    forecasts=forecasts))
    return predictions, folds


def score_models(predictions):
    """Reuse the project's paired scoring, including its non-overlap convention."""
    if not predictions:
        return {"status": "NO_ELIGIBLE_FOLDS"}
    names = set(predictions[0]["forecasts"])
    if "climate" not in names or any(set(x["forecasts"]) != names for x in predictions):
        raise ValueError("unmatched_predictions")
    models = {}
    for name in sorted(names):
        # Report direct paired increments against the more restricted model.
        refs = {"climate"}
        if name in ("market", "volatility"):
            refs.add("issuer")
        if name == "prices":
            refs.update(("issuer", "volatility", "market"))
        if name == "full":
            refs.update(("prices", "issuer", "cohort", *("omit_"+g for g in BLOCKS)))
        if name == "severity":
            refs.add("full" if "full" in names else "prices")
        if name == "climate":
            refs.clear()
        cohort = []
        for x in predictions:
            f = x["forecasts"]
            reference = {k: f[k] for k in sorted(refs)}
            cohort.append(dict(origin=x["origin"], start=x["start"], end=x["end"], ticker=x["ticker"],
                               realized_return=x["realized_return"], probabilities=f[name],
                               references=dict(uniform=[.25]*4, **reference)))
        models[name] = evaluate(cohort)
        # The two directional scores are tied by construction. Do not infer
        # precision from floating point residuals of the within-sign rescaling.
        if name == "severity":
            stats = models[name]["comparisons"]["climate"]["metrics"]
            for key in ("brier", "log_loss"):
                if abs(stats[key]["improvement"]) > 1e-12:
                    raise ValueError("direction_not_preserved")
                stats[key].update(improvement=0., skill=0.)
                stats[key]["hac"].update(improvement=0., ci95=None, status="FIXED_DIRECTION")
    return dict(status="SUCCESS", models=models)


def _breakdown(predictions):
    """Compact equal-date descriptive slices without interpreting small samples."""
    dates = Counter(x["origin"] for x in predictions)
    scores = {}
    for x in predictions:
        band = int(np.searchsorted([-.1, 0., .1], round(x["realized_return"], 12), side="right"))
        for name, forecast_p in x["forecasts"].items():
            stats = scores.setdefault(name, Counter())
            for key, val in _score(forecast_p, band).items():
                stats[key] += val / dates[x["origin"]] / len(dates)
    return dict(rows=len(predictions), dates=len(dates), scores=scores)


def rotation_check(predictions, reference):
    """Shift the first retained date and greedily keep non-overlapping outcomes."""
    by_origin, periods = {}, {}
    for x in predictions:
        origin = x["origin"]
        periods[origin] = x["start"], x["end"]
        by_origin.setdefault(origin, []).append(x)
    origins = sorted(by_origin)
    daily = {d: _breakdown(rows)["scores"] for d, rows in by_origin.items()}
    models = sorted(set(daily[origins[0]]) - {reference})
    metrics = ("brier", "rps")
    shifts = {name: {k: [] for k in metrics} for name in models}
    for offset in range(min(21, len(origins))):
        previous, sample = "", []
        for d in origins[offset:]:
            start, end = periods[d]
            if start >= previous:
                sample.append(daily[d])
                previous = end
        for name in models:
            for key in metrics:
                diff = sum(v[reference][key]-v[name][key] for v in sample)/len(sample)
                shifts[name][key].append(0. if abs(diff) < 1e-14 else diff)
    return {name: {k: dict(starts=len(v), favorable=sum(x > 0 for x in v),
                           min=min(v), median=median(v), max=max(v)) for k, v in mv.items()}
            for name, mv in shifts.items()}


def summarize(predictions, folds):
    summary = score_models(predictions)
    if not predictions:
        return dict(summary, folds=folds)
    summary.update(folds=folds, by_year={}, by_ticker={},
                   first_origin=predictions[0]["origin"], last_origin=predictions[-1]["origin"],
                   last_maturity=predictions[-1]["end"], rotations=rotation_check(predictions, "climate"))
    for key, out in [("ticker", "by_ticker"), ("origin", "by_year")]:
        groups = {}
        for x in predictions:
            label = x[key] if key == "ticker" else x[key][:4]
            groups.setdefault(label, []).append(x)
        summary[out] = {k: _breakdown(g) for k, g in sorted(groups.items())}
    summary["recent_2023_onwards"] = _breakdown([x for x in predictions if x["origin"] >= "2023-01-01"])
    return summary
