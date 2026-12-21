"""Post hoc input diagnostics. Kept outside the portfolio experiment."""

import numpy as np
import pandas as pd
from scipy.stats import linregress
from research.experiments.exp003.vintages import asof, METRICS
from research.experiments.exp003.valuation import bridge
from research.experiments.first_us_dataset import filings_before, COMPANIES, ASOF
from research.finance import dcf, wacc


def cash_errors(db):
    # CFO less cash capex, not the FCFF proxy with after-tax interest.
    out = {}
    for s in COMPANIES:
        releases = db.execute(
            """select period,min(accepted) from versions
         where ticker=? and tag=? group by period order by period""",
            [s, METRICS[0]],
        ).fetchall()
        scores = []
        prev = None
        for period, stamp in releases:
            df = asof(db, stamp)
            tab = df[df.ticker == s].pivot(
                index="period", columns="tag", values="amount"
            )
            if not set(METRICS[:2]).issubset(tab):
                continue
            f = (tab[METRICS[0]] - tab[METRICS[1]]).loc[:period].dropna()
            if not len(f) or f.index[-1] != period or min(f) <= 0:
                continue
            if prev is not None:
                prior, cut, base, pred = prev
                if (
                    cut < stamp
                    and 350 <= (pd.Timestamp(period) - pd.Timestamp(prior)).days <= 381
                ):
                    scores.append(
                        dict(
                            origin=prior,
                            outcome=period,
                            forecast_error=pred / f.iloc[-1] - 1,
                            flat_error=base / f.iloc[-1] - 1,
                        )
                    )
            prev = None
            if (
                len(f) >= 3
                and pd.to_datetime(f.index)
                .to_series()
                .diff()
                .dt.days.iloc[1:]
                .between(350, 381)
                .all()
            ):
                prev = (
                    period,
                    stamp,
                    f.iloc[-1],
                    f.iloc[-1] * (1 + f.pct_change(fill_method=None).median()),
                )
        out[s] = scores
    return out


def valuation(db, load, frames, folder, macro):
    cutoff = "2024-12-31"
    available = filings_before(load("MSFT_sec_submissions.json"), COMPANIES["MSFT"])
    shares = load("MSFT_sec_companyfacts.json")["facts"]["dei"][
        "EntityCommonStockSharesOutstanding"
    ]["units"]["shares"]
    candidates = [
        x
        for x in shares
        if x["accn"] in available
        and x["end"] <= cutoff
        and x["filed"] == available[x["accn"]]["filing_date"]
        and x["form"] == available[x["accn"]]["form"]
    ]
    last = max(
        candidates, key=lambda x: (x["end"], available[x["accn"]]["available_at"])
    )
    n = last["val"]
    rows = asof(db, ASOF)
    data = (
        rows[rows.ticker == "MSFT"]
        .pivot(index="period", columns="tag", values="amount")
        .loc["2020-06-30":]
    )
    cfo, capex, interest, tax, pretax = [data[k] for k in METRICS]
    rate = tax / pretax
    fcff = cfo - capex + interest * (1 - rate)
    growth = fcff.pct_change(fill_method=None).median()
    debt = (
        data.LongTermDebtCurrent + data.LongTermDebtNoncurrent + data.CommercialPaper
    ).tail(2)
    kd = interest.iloc[-1] / np.mean(debt.to_numpy())
    liquid = (
        data.CashAndCashEquivalentsAtCarryingValue + data.ShortTermInvestments
    ).iloc[-1]
    close = frames["MSFT"].close
    weight = debt.iloc[-1] / (debt.iloc[-1] + n * close.iloc[-1])
    index = pd.read_csv(
        folder / "spindex", index_col=0, parse_dates=True
    ).SP500.reindex(close.index)
    pair = pd.concat([index, close], axis=1).iloc[-505:]
    if len(pair) != 505 or not np.isfinite(pair).all().all():
        raise ValueError("incomplete beta history")
    x, y = pair.pct_change(fill_method=None).iloc[1:].to_numpy().T
    beta = linregress(x, y).slope
    rf = macro["DGS10"][cutoff]["level"] / 100
    scenarios = []
    for premium in (0.035, 0.05, 0.065):
        k = wacc(rf + beta * premium, kd, weight, rate.iloc[-1])
        ev, tv = dcf(fcff.iloc[-1], growth, k, 0.025)
        _, unit = bridge(ev, liquid, debt.iloc[-1], n)
        scenarios.append(
            dict(assumed_erp=premium, wacc=k, unit=unit, terminal_fraction=tv / ev)
        )
    return dict(
        beta_price_only_504=beta,
        rf=rf,
        market_debt_weight=weight,
        reported_shares=n,
        share_date=last["end"],
        share_accession=last["accn"],
        scenarios=scenarios,
        cfo_less_capex_errors=cash_errors(db),
    )
