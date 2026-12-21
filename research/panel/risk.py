"""Auxiliary historical French portfolio tests. No stocks or executable orders.

Use the private French adapter output. FF5 and portfolio files have a common
retrospective CRSP upstream. Nominal monthly RF funds uninvested cash.
"""

from pathlib import Path
import json
import sys
import numpy as np
import pandas as pd
from scipy.optimize import brentq
from statsmodels.regression.linear_model import OLS

FEE = 0.001
CAP = 0.75
FACTORS = ["Mkt-RF", "SMB", "HML", "RMW", "CMA"]


def targets(past):
    """Only the most recent 12 complete months of each expanding origin."""
    if len(past) < 12:
        raise ValueError("insufficient history")
    cov = past.tail(12).cov().to_numpy()
    sd = np.sqrt(cov.diagonal())
    if not np.isfinite(cov).all() or np.any(sd <= 0):
        raise ValueError("unidentified risk")
    inv = (1 / sd) / (1 / sd).sum()
    equal = np.full(len(sd), 1 / len(sd))

    def vol(w):
        return np.sqrt(w @ cov @ w)

    a, b = vol(inv), vol(equal)
    if min(a, b) <= 0 or not np.isfinite([a, b]).all():
        raise ValueError("undefined common volatility")
    v = CAP * min(a, b)
    plans = {
        "vol_inverse": inv * (v / a),
        "vol_equal": equal * (v / b),
        "gross_inverse": inv * CAP,
        "gross_equal": equal * CAP,
    }
    if abs(vol(plans["vol_inverse"]) - vol(plans["vol_equal"])) > 1e-12:
        raise ValueError("volatility mismatch")
    return plans, {k: float(vol(w)) for k, w in plans.items()}


def step(old, w, r, rf):
    """Opening NAV normalized to one. Fee on absolute buys plus sells."""
    if (
        not np.isfinite([old, w, r]).all()
        or not np.isfinite(rf)
        or rf <= -1
        or r.min() <= -1
        or min(w) < 0
        or min(old) < 0
        or old.sum() > 1 + 1e-12
        or w.sum() > CAP + 1e-12
    ):
        raise ValueError("invalid mark or exposure")
    v = brentq(lambda x: x + FEE * np.abs(x * w - old).sum() - 1.0, 0.0, 1.0)
    turnover = np.abs(v * w - old).sum()
    cash = v * (1 - w.sum())
    holdings = v * w * (1 + r)
    end = holdings.sum() + cash * (1 + rf)
    if end <= 0 or cash < 0 or abs(v + FEE * turnover - 1) > 1e-11:
        raise ValueError("cash reconciliation")
    return holdings / end, dict(
        net=end - 1,
        fee=turnover * FEE,
        turnover=turnover,
        gross=w.sum(),
        end_gross=holdings.sum() / end,
    )


def ce(x):
    """Monthly excess-return mean minus 1.5 times sample variance."""
    return x.mean(axis=-1) - 1.5 * x.var(axis=-1, ddof=1)


def paired(x, y):
    """Paired moving blocks; interval by percentiles, centered two-sided null."""
    n = len(x)
    if n != len(y) or n < 12 or n % 6:
        raise ValueError("need complete six-month blocks")
    rng = np.random.default_rng(481)
    starts = rng.integers(0, n - 6 + 1, (2000, n // 6))
    idx = (starts[:, :, None] + np.arange(6)).reshape(2000, n)
    point = float(ce(x) - ce(y))
    draws = ce(x[idx]) - ce(y[idx])
    p = (1 + np.count_nonzero(abs(draws - point) >= abs(point))) / (len(draws) + 1)
    return dict(
        ce_gap=point,
        bootstrap95=np.quantile(draws, [0.025, 0.975]).tolist(),
        bootstrap_p_two_sided=float(p),
    )


def alpha(x, ff):
    design = np.column_stack((np.ones(len(ff)), ff[FACTORS].to_numpy()))
    if np.linalg.matrix_rank(design) != 6:
        raise ValueError("rank deficient factors")
    fit = OLS(x, design).fit(cov_type="HAC", cov_kwds={"maxlags": 6})
    return dict(
        monthly=float(fit.params[0]),
        ci95=fit.conf_int()[0].tolist(),
        p_two_sided=float(fit.pvalues[0]),
        betas=dict(zip(FACTORS, fit.params[1:].tolist())),
    )


def summarize(book, ff):
    x = book.net.to_numpy() - ff.RF.to_numpy()
    nav = np.r_[1.0, np.cumprod(1 + book.net.to_numpy())]
    return dict(
        mean_monthly_excess=x.mean(),
        monthly_ce=ce(x),
        ending_multiple=nav[-1],
        max_drawdown=float((nav / np.maximum.accumulate(nav) - 1).min()),
        monthly_realized_volatility=book.net.std(),
        mean_open_gross=book.gross.mean(),
        mean_end_gross=book.end_gross.mean(),
        mean_monthly_turnover=book.turnover.mean(),
        mean_monthly_fee=book.fee.mean(),
        total_fee_per_initial_nav=nav[:-1] @ book.fee.to_numpy(),
        ff5_hac6=alpha(x, ff) if np.any(x != 0) else None,
    )


def study(folder, out):
    data = {}
    idx = pd.date_range("2010-01-31", "2021-12-31", freq="ME")
    for name in ["ff5", "industry", "profitability", "book_market"]:
        frame = pd.read_parquet(folder / (name + ".parquet"))
        if not frame.index.equals(idx) or not np.isfinite(frame).all().all():
            raise ValueError("unsealed sample, missing or misaligned inputs")
        data[name] = frame
    industry = data["industry"]
    if industry.shape[1] != 49:
        raise ValueError("expected 49 industry portfolios")
    ff = data["ff5"].loc["2015":]
    old = {}
    rows = []
    # Each annual validation fold is visited once. Drift carries across folds.
    for year in range(2015, 2022):
        for date in ff.loc[str(year)].index:
            past = industry.iloc[: idx.get_loc(date)]
            plans, ex_ante = targets(past)
            r = industry.loc[date].to_numpy()
            rf = ff.at[date, "RF"]
            for name, w in plans.items():
                old[name], stats = step(old.get(name, np.zeros(49)), w, r, rf)
                rows.append(
                    dict(
                        date=date,
                        year=year,
                        name=name,
                        history_end=past.index[-1],
                        ex_ante_vol=ex_ante[name],
                        **stats,
                    )
                )
    out.mkdir(parents=True, exist_ok=False)
    df = pd.DataFrame(rows)
    df.to_csv(out / "risk_ledger.csv", index=False)
    books = {name: d.set_index("date") for name, d in df.groupby("name")}
    for name, v, g in [("cash", ff.RF, 0.0), ("market", ff["Mkt-RF"] + ff.RF, 1.0)]:
        # Published series, no assumed executable trading of the market index.
        books[name] = pd.DataFrame(
            dict(net=v, gross=g, end_gross=g, turnover=0.0, fee=0.0)
        )
    results = dict(
        months=len(ff),
        seed=481,
        fee=FEE,
        primary="vol",
        portfolios={k: summarize(b, ff) for k, b in books.items()},
        comparisons={},
        proxies={},
    )
    for scale in ("vol", "gross"):
        a, b = [books[scale + "_" + s] for s in ("inverse", "equal")]
        x, y = [(f.net - ff.RF).to_numpy() for f in [a, b]]
        sample = paired(x, y)
        risk_key = "ex_ante_vol" if scale == "vol" else "gross"
        sample["max_target_gap"] = float((a[risk_key] - b[risk_key]).abs().max())
        sample["spread_ff5_hac6"] = alpha(x - y, ff)
        sample["annual_folds"] = {
            str(year): float(
                ce(x[ff.index.year == year]) - ce(y[ff.index.year == year])
            )
            for year in range(2015, 2022)
        }
        results["comparisons"][scale] = sample
    for name in ("profitability", "book_market"):
        sort = data[name].loc[ff.index]
        diff = (sort["Hi 20"] - sort["Lo 20"]).to_numpy()
        results["proxies"][name] = dict(
            mean_monthly_spread=diff.mean(), ff5_hac6=alpha(diff, ff)
        )
    (out / "risk.json").write_text(
        json.dumps(results, allow_nan=False, indent=2) + "\n"
    )
    return results


if __name__ == "__main__":
    study(Path(sys.argv[1]), Path(sys.argv[2]))
