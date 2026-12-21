"""Frozen return and downside diagnostics. All predictors are known at formation."""

import numpy as np
import pandas as pd
from statsmodels.regression.linear_model import OLS
from statsmodels.stats.multitest import multipletests
from .risk import alpha

CONTROLS = ["lag_ret", "vol", "size"]
SPECS = {
    "H1": ("activity", "excess1", 1),
    "H2": ("manager_delta", "excess1", 1),
    "H3": ("cash_score", "excess12", 12),
    "H4": ("book_to_market", "excess12", 12),
    "H5": ("impact", "loss", 1),
}


def ranked(x, signals):
    """No future-label eligibility in the ranking or in the decision sets."""
    frame = x.dropna(subset=CONTROLS + ["sic2"]).copy()
    if signals == ["activity"]:
        frame = frame[frame.lag_ret < 0].copy()
    if len(signals) == 1:
        frame = frame.dropna(subset=signals)
    else:
        frame.loc[frame.lag_ret >= 0, "activity"] = np.nan
    cols = CONTROLS + signals
    frame[cols] = frame.groupby("day")[cols].rank(pct=True) - 0.5
    return frame[frame.groupby("day").cik.transform("size") >= 30].copy()


def hac(dates, values, lag):
    # Zero scores at missing calendar months, not artificial zero returns.
    t = pd.PeriodIndex(dates, freq="M")
    grid = pd.Series(np.asarray(values), index=t).reindex(
        pd.period_range(t.min(), t.max(), freq="M")
    )
    mask = grid.notna().to_numpy(float)
    fit = OLS(grid.fillna(0.0).to_numpy(), mask[:, None]).fit(
        cov_type="HAC", cov_kwds={"maxlags": lag}
    )
    if not (np.isfinite(fit.pvalues[0]) and fit.bse[0] > 0):
        return {}
    return dict(p=float(fit.pvalues[0]), ci95=fit.conf_int()[0].tolist(), lags=lag)


def slopes(frame, sig, label, h):
    done = frame.dropna(subset=[label])
    eligible = done[done.groupby(["day", "sic2"]).cik.transform("size") >= 2]
    months = []
    used = []
    for d, g in eligible.groupby("day"):
        if len(g) < 30:
            continue
        z = g[CONTROLS + [sig, label]]
        y = (z - z.groupby(g.sic2).transform("mean")).to_numpy(dtype=float)
        beta, _, rank, _ = np.linalg.lstsq(y[:, :-1], y[:, -1], rcond=None)
        if rank != len(CONTROLS) + 1:
            continue
        months.append(
            dict(day=d, slope=beta[-1], n=len(g), industries=g.sic2.nunique())
        )
        used.append(g.index)
    use = eligible.loc[np.concatenate(used)] if used else eligible.iloc[:0]
    result = dict(
        observed=len(done),
        months=len(months),
        rows=len(use),
        issuers=use.cik.nunique(),
        industries=use.sic2.nunique(),
        zero_audited_lookback=int(use.seen_days.eq(0).sum()),
    )
    s = pd.DataFrame(months)
    if len(s):
        result.update(
            mean=float(s.slope.mean()),
            first=str(s.day.min().date()),
            last=str(s.day.max().date()),
            yearly={
                str(y): float(v)
                for y, v in s.groupby(s.day.dt.year).slope.mean().items()
            },
        )
    if len(s) >= 12:
        result.update(hac(s.day, s.slope, 12 if h == 12 else 6))
    return result, s


def folds(frame, label, h):
    # A December outcome can only train a model in the next calendar year.
    month = frame.day.dt.to_period("M")
    for year in range(2015, 2022):
        train = frame[
            (month + h < pd.Period(f"{year}-01", freq="M")) & frame[label].notna()
        ]
        test = frame[frame.day.dt.year == year]
        if train.day.nunique() >= 6 and not test.empty:
            yield year, train, test


def design(train, test, columns):
    # Industry intercepts are learned only for sectors in training.
    # Centering gives an unseen industry the training-average sector effect.
    names = sorted(train.sic2.unique())
    shares = train.sic2.value_counts(normalize=True).reindex(names).to_numpy()

    def matrix(f):
        dummy = (
            pd.get_dummies(f.sic2, dtype=float)
            .reindex(columns=names, fill_value=0)
            .to_numpy()
        )
        dummy -= dummy.sum(axis=1, keepdims=True) * shares
        return np.column_stack(
            [np.ones(len(f)), dummy, f[columns].to_numpy(dtype=float)]
        )

    return matrix(train), matrix(test)


def forecast(frame, sig, label, h):
    errors = []
    for year, train, test in folds(frame, label, h):
        a, b = design(train, test, CONTROLS + [sig])
        y = train[label].to_numpy()
        row = test[["security_id", "day", label]].copy()
        for key, cut in [("base", -1), ("plus", None)]:
            coef = np.linalg.lstsq(a[:, :cut], y, rcond=None)[0]
            row[key] = b[:, :cut] @ coef
        row["year"] = year
        row["train_origin_max"] = train.day.max()
        errors.append(row.rename(columns={label: "actual"}))
    if not errors:
        return dict(scored=0), pd.DataFrame()
    attempts = pd.concat(errors)
    done = attempts.dropna(subset=["actual"])

    def metrics(f):
        if not len(f):
            return {"scored": 0}
        m1 = ((f.base - f.actual) ** 2).mean()
        m2 = ((f.plus - f.actual) ** 2).mean()
        return dict(
            scored=len(f),
            baseline_mse=m1,
            augmented_mse=m2,
            gain=1 - m2 / m1 if m1 > 0 else None,
        )

    return dict(
        attempted=len(attempts),
        **metrics(done),
        years={str(k): metrics(v) for k, v in done.groupby("year")},
    ), attempts


def factor_check(frame, sig, ff):
    # Rank thresholds are fixed at origin. Do not promote this spread to a portfolio.
    spread = {}
    for day, g in frame.groupby("day"):
        hi = g.loc[g[sig] > 0.25, "r1"].dropna()
        lo = g.loc[g[sig] <= -0.25, "r1"].dropna()
        if min(len(hi), len(lo)) >= 5:
            spread[day.to_period("M") + 1] = hi.mean() - lo.mean()
    if len(spread) < 12:
        return {"months": len(spread)}
    series = pd.Series(spread).sort_index()
    r = ff.loc[series.index]
    return dict(
        months=len(series),
        mean=series.mean(),
        observed_month_ff5=alpha(series.to_numpy(), r),
    )


def adjust(tests):
    raw = [tests[k].get("p", 1.0) for k in [*SPECS, "H6"]]
    for k, p in zip([*SPECS, "H6"], multipletests(raw, method="holm")[1], strict=True):
        r = tests[k]
        r["holm"] = float(p)
        r["finding"] = "insufficient"
        if "p" not in r:
            r["finding"] = "unidentified"
        elif p < 0.05 and r["ci95"][1] < 0:
            r["finding"] = "opposite_direction"
        elif (
            p < 0.05
            and r["ci95"][0] > 0
            and (k == "H6" or (r["forecast"].get("gain") or 0) > 0)
        ):
            r["finding"] = "proxy_for_further_validation_only"
    return tests


def estimate(x, ff, risk, out):
    tests = {}
    for k, (sig, label, h) in SPECS.items():
        frame = ranked(x, [sig])
        stats, monthly = slopes(frame, sig, label, h)
        stats.update(origin_rows=len(frame), signal=sig, target=label, horizon=h)
        stats["exclude_observed_mismatches"] = slopes(
            frame[~frame[f"bad{h}"]], sig, label, h
        )[0]
        if k in ("H1", "H2"):
            stats["factor_check"] = factor_check(frame, sig, ff)
        stats["forecast"], pred = forecast(frame, sig, label, h)
        monthly.to_csv(out / f"{k}_slopes.csv", index=False)
        pred.to_parquet(out / f"{k}_forecasts.parquet", index=False)
        tests[k] = stats
    v = risk["comparisons"]["vol"]
    tests["H6"] = dict(
        mean=v["ce_gap"],
        ci95=v["bootstrap95"],
        p=v["bootstrap_p_two_sided"],
        months=risk["months"],
        signal="inverse volatility vs equal, ex ante vol matched",
        target="industry monthly CE change",
        gross_match=risk["comparisons"]["gross"]["ce_gap"],
    )
    return adjust(tests)
