"""USD enterprise bridge and scenario dependence. No probability forecast."""

import numpy as np
from research.finance import dcf, wacc
from scipy.stats import norm, spearmanr, triang

from .vintages import METRICS, SHARES


def bridge(ev, liquid, debt, shares):
    if (
        not np.isfinite([liquid, debt, shares]).all()
        or min(liquid, debt) < 0
        or shares <= 0
        or not np.isfinite(ev).all()
    ):
        raise ValueError("invalid capital structure")
    equity = ev + liquid - debt
    return equity, equity / shares


def value(rows, root):
    data = (
        rows[rows.ticker == "MSFT"]
        .pivot(index="period", columns="tag", values="amount")
        .loc["2020-06-30":]
    )
    if data.index.tolist() != [f"{year}-06-30" for year in range(2020, 2025)]:
        raise ValueError("incomplete annual history")
    cfo, capex, interest, tax, pretax = [data[k] for k in METRICS]
    rate = tax / pretax
    flows = cfo - capex + interest * (1 - rate)
    if not np.isfinite(flows).all() or flows.min() <= 0:
        raise ValueError("invalid FCFF proxy")
    growth = flows.pct_change(fill_method=None).iloc[1:]
    g = float(growth.median())
    latest = data.iloc[-1]
    debt_series = (
        data.LongTermDebtCurrent + data.LongTermDebtNoncurrent + data.CommercialPaper
    ).tail(2)
    debt = debt_series.iloc[-1]
    kd = interest.iloc[-1] / np.mean(debt_series.to_numpy())
    weight = debt / (debt + latest.StockholdersEquity)
    liquid = latest.CashAndCashEquivalentsAtCarryingValue + latest.ShortTermInvestments
    shares = latest[SHARES]
    tax = rate.iloc[-1]
    cash = flows.iloc[-1]
    k = wacc(0.095, kd, weight, tax)
    ev, tv = dcf(cash, g, k, 0.025)
    equity, unit = bridge(ev, liquid, debt, shares)

    def price(a, b, c):
        return bridge(dcf(cash, a, b, c)[0], liquid, debt, shares)[1]

    scenarios = simulate(
        root, cash, liquid, debt, shares, kd, weight, tax, growth.min(), g, growth.max()
    )
    return dict(
        fcff=flows.to_dict(),
        growth=g,
        kd=kd,
        book_debt_weight=weight,
        wacc=k,
        tax=tax,
        debt=debt,
        liquid=liquid,
        shares=shares,
        ev=ev,
        terminal_fraction=tv / ev,
        equity=equity,
        usd_per_diluted_share=unit,
        per_share_wacc_plus_100bp=price(g, k + 0.01, 0.025),
        per_share_growth_minus_100bp=price(g - 0.01, k, 0.025),
        scenario_dependence=scenarios,
    )


def forecast_errors(db):
    """One-year FCFF proxy errors using the first available annual release."""
    from .vintages import asof

    releases = db.sql("""select period,min(accepted) as stamp from versions
      where ticker='MSFT' and tag='NetCashProvidedByUsedInOperatingActivities'
      and period>='2022-06-30' group by period order by period""").fetchall()
    results = {}
    previous = None
    for period, stamp in releases:
        rows = asof(db, stamp)
        panel = (
            rows[rows.ticker == "MSFT"]
            .pivot(index="period", columns="tag", values="amount")
            .loc["2020-06-30":period]
        )
        cfo, capex, interest, tax, pretax = [panel[k] for k in METRICS]
        flow = cfo - capex + interest * (1 - tax / pretax)
        if len(flow) < 2 or not np.isfinite(flow).all():
            raise ValueError("incomplete forecast inputs")
        realized = flow.iloc[-1]
        if previous is not None:
            base, pred = previous
            results[period] = dict(
                actual=realized,
                predicted=pred,
                relative_error=pred / realized - 1,
                flat_relative_error=base / realized - 1,
            )
        previous = realized, realized * (1 + flow.pct_change(fill_method=None).median())
    if len(results) != 2:
        raise ValueError("expected two annual outcomes")
    return results


def simulate(root, cash, liquid, debt, shares, kd, weight, tax, lo, g, hi):
    """Generate the same common draws for private replay and public R checks."""

    def price(a, b, c):
        return bridge(dcf(cash, a, b, c)[0], liquid, debt, shares)[1]

    # Common random numbers isolate scenario dependence.
    z, u, v = np.random.default_rng(3003).standard_normal((3, 20000))
    gs = triang.ppf(norm.cdf(z), (g - lo) / (hi - lo), loc=lo, scale=hi - lo)
    ts = triang.ppf(norm.cdf(v), 0.5, loc=0.015, scale=0.02)
    scenarios = {}
    for rho in [-0.6, 0, 0.6]:
        ke = triang.ppf(
            norm.cdf(rho * z + np.sqrt(1 - rho**2) * u), 0.5, loc=0.075, scale=0.04
        )
        ks = wacc(ke, kd, weight, tax)
        prices = price(gs, ks, ts)
        scenarios[str(rho)] = dict(
            p05_p50_p95=np.quantile(prices, [0.05, 0.5, 0.95]).tolist(),
            rank_correlations={
                key: float(spearmanr(x, prices).statistic)
                for key, x in zip(["growth", "wacc", "terminal"], [gs, ks, ts])
            },
        )
        np.savetxt(
            root / f"scenario_{rho}.csv",
            np.column_stack([gs, ks, ts, prices]),
            delimiter=",",
            header="growth,wacc,terminal,unit",
            comments="",
        )
    return scenarios
