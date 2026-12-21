"""Historical counterfactuals only. No external execution interface."""

import numpy as np
import pandas as pd
from backtesting import Backtest, Strategy
from research.finance import tail_loss, total_wealth
from statsmodels.regression.linear_model import OLS
from statsmodels.stats.multitest import multipletests

from .vintages import SHARES, asof

COST = 0.001


def index_bars(frame):
    # Index units. Ex-date buyers do not collect the overnight distribution.
    path = 100 * total_wealth(frame, basis="split_adjusted")
    opening = path.shift(1) * (frame.open + frame.dividend) / frame.close.shift(1)
    return pd.DataFrame(
        dict(
            Open=opening,
            Close=path,
            High=np.maximum(opening, path),
            Low=np.minimum(opening, path),
        )
    ).iloc[1:]


def budget(mom, es):
    if not np.isfinite([mom, es]).all() or len(es) != 3:
        raise ValueError("bad portfolio inputs")
    plan = 0.25 * ((np.array(mom) > 0) & (np.array(es) <= 0.06))
    bound = plan @ np.maximum(es, 0)
    return plan * min(1, 0.015 / bound if bound else 1)


def signals(db, prices, bars, calendar, root):
    ix = bars["MSFT"].index
    ends = ix.to_series().groupby(ix.to_period("M")).last().iloc[-25:-1]
    if len(ends) != 24 or str(ends.index[0]) != "2022-12":
        raise ValueError("wrong test window")
    plans = []
    panel = []
    for date in ends:
        rows = asof(db, calendar.session_close(date))
        block = []
        for name, frame in prices.items():
            facts = rows[rows.ticker == name]
            table = facts.pivot(index="period", columns="tag", values="amount")
            now, prev = table.iloc[-1], table.iloc[-2]
            if (
                not 350
                <= (pd.Timestamp(table.index[-1]) - pd.Timestamp(table.index[-2])).days
                <= 381
            ):
                raise ValueError("nonconsecutive fiscal years")
            # Convert historical diluted shares to the fixed split units of
            # the pinned price file. No future return enters this identity.
            share = facts[
                (facts.period == table.index[-1]) & (facts.tag == SHARES)
            ].iloc[0]
            splits = frame.loc[
                frame.index
                > share.accepted.tz_convert("America/New_York").tz_localize(None),
                "split_ratio",
            ]
            cap = now[SHARES] * splits[splits > 0].prod() * frame.at[date, "close"]
            path = bars[name].Close.loc[:date].tail(127)
            if len(path) != 127 or cap <= 0 or prev.NetIncomeLoss <= 0:
                raise ValueError("invalid history")
            block.append(
                dict(
                    date=date,
                    ticker=name,
                    period=table.index[-1],
                    value=now.NetIncomeLoss / cap,
                    quality=now.NetIncomeLoss / now.Assets,
                    growth=now.NetIncomeLoss / prev.NetIncomeLoss - 1,
                    momentum=path.iloc[-1] / path.iloc[0] - 1,
                    es=tail_loss(path.pct_change().iloc[1:])[1],
                )
            )
        b = pd.DataFrame(block).set_index("ticker")
        if not np.isfinite(b.select_dtypes("number")).all().all():
            raise ValueError("factor coverage")
        plans.append(pd.Series(budget(b.momentum, b.es), index=b.index, name=date))
        panel.extend(block)
    pd.DataFrame(panel).to_csv(root / "signals.csv", index=False)
    return pd.DataFrame(plans), pd.DataFrame(panel)


def factors(panel, bars, root):
    spreads = []
    for date, block in panel.groupby("date"):
        ret = {}
        for name, b in bars.items():
            forward = b.loc[b.index > date]
            entry = forward.Open.iloc[0]
            next_month = forward.loc[
                forward.index.to_period("M") > forward.index[0].to_period("M")
            ]
            ret[name] = (
                next_month.Open.iloc[0] if len(next_month) else forward.Close.iloc[-1]
            ) / entry - 1
        row = {}
        for key in ["value", "quality", "growth", "momentum"]:
            rank = block.sort_values(key)
            if not rank[key].is_unique:
                raise ValueError("undefined rank tie")
            row[key] = ret[rank.ticker.iloc[-1]] - ret[rank.ticker.iloc[0]]
        spreads.append(row)
    df = pd.DataFrame(spreads)
    df.to_csv(root / "spreads.csv", index=False)
    result = {}
    for key, x in df.items():
        fit = OLS(x, np.ones((len(x), 1))).fit(cov_type="HAC", cov_kwds={"maxlags": 2})
        result[key] = dict(
            mean=x.mean(), p=fit.pvalues.iloc[0], hac95=fit.conf_int().iloc[0].tolist()
        )
    for item, p in zip(
        result.values(),
        multipletests([z["p"] for z in result.values()], method="holm")[1],
    ):
        item["holm"] = p
    return result


class Sleeve(Strategy):
    def init(self):
        self.marks = []

    def next(self):
        units = self.position.size
        self.marks.append((self.data.index[-1], self.equity, units))
        target = self.data.Plan[-1]
        if np.isnan(target):
            return
        if not target:
            if units:
                self.position.close()
        elif not units:
            self.buy(size=0.99 * target / 0.25)
        elif target < 0.25:
            desired = int(0.99 * target / 0.25 * self.equity / self.data.Close[-1])
            if desired < units:
                self.position.close(portion=(units - desired) / units)


def ledger(bars, plans, passive, root):
    label = "passive" if passive else "trend"
    total = 25000.0
    exposures = {}
    sleeves = {}
    fees = 0.0
    turnover = 0.0
    fills = 0
    for name, b in bars.items():
        data = b.iloc[b.index.get_loc(plans.index[0]) - 1 :].copy()
        data["Plan"] = np.nan
        if passive:
            data.loc[plans.index[0], "Plan"] = 0.25
        else:
            data.loc[plans.index, "Plan"] = plans[name]
        stats = Backtest(
            data, Sleeve, cash=25000, commission=COST, finalize_trades=False
        ).run()
        marks = pd.DataFrame(
            stats["_strategy"].marks, columns=["date", "wealth", "units"]
        ).set_index("date")
        change = marks.units.diff().fillna(marks.units)
        volume = change * data.Open.reindex(marks.index)
        marks["fee"] = volume.abs() * COST
        marks["cash"] = 25000 - (volume + marks.fee).cumsum()
        exposure = marks.units * data.Close.reindex(marks.index)
        np.testing.assert_allclose(
            marks.cash + exposure, marks.wealth, rtol=1e-11, atol=1e-8
        )
        if (
            marks.cash.min() < -1e-7
            or marks.units.min() < 0
            or marks.units.iloc[0] != 0
        ):
            raise ValueError("invalid financing or timing")
        marks.to_csv(root / f"{label}_{name}.csv")
        sleeves[name] = marks.wealth.iloc[-1]
        total = total + marks.wealth
        fees += marks.fee.sum()
        turnover += volume.abs().sum()
        fills += int((change != 0).sum())
        exposures[name] = exposure
    weights = pd.DataFrame(exposures).div(total, axis=0)
    gross = weights.sum(axis=1)
    breaches = (gross > 0.75 + 1e-10) | (weights.max(axis=1) > 0.25 + 1e-10)
    # Actual end-of-day exposures, including between-review drift.
    daily = pd.DataFrame(
        {s: b.Close.pct_change(fill_method=None) for s, b in bars.items()}
    )
    bounds = []
    for date, w in weights.iterrows():
        risk = daily.loc[:date].tail(126)
        bounds.append(sum(w[s] * max(0, tail_loss(risk[s])[1]) for s in w.index))
    return total, dict(
        es_bound_breach_days=int((np.array(bounds) > 0.015 + 1e-10).sum()),
        max_es_bound=max(bounds),
        ending=total.iloc[-1],
        net_return=total.iloc[-1] / 100000 - 1,
        max_drawdown=(total / total.cummax() - 1).min(),
        fees=fees,
        turnover_usd=turnover,
        fills=fills,
        sleeve_ending=sleeves,
        peak_gross=gross.max(),
        peak_name=weights.max().max(),
        drift_days=int(breaches.sum()),
    )


def run(db, prices, calendar, root):
    bars = {s: index_bars(x) for s, x in prices.items()}
    plans, panel = signals(db, prices, bars, calendar, root)
    plans.to_csv(root / "plans.csv")
    trend, a = ledger(bars, plans, False, root)
    passive, b = ledger(bars, plans, True, root)
    gap = (trend - passive).resample("ME").last().diff().dropna()
    np.testing.assert_allclose(gap.sum(), a["ending"] - b["ending"], atol=1e-7)
    # Attribute relative P&L without claiming a causal effect of trading.
    active = trend.resample("ME").last().diff().dropna()
    held = passive.resample("ME").last().diff().dropna()
    paid_loss = (-active).clip(lower=0)
    missed = (held.clip(lower=0) - active.clip(lower=0)).clip(lower=0)
    avoided = ((-held).clip(lower=0) - paid_loss).clip(lower=0)
    by_name = {s: a["sleeve_ending"][s] - b["sleeve_ending"][s] for s in bars}
    np.testing.assert_allclose(sum(by_name.values()), gap.sum(), atol=1e-7)
    return dict(
        active_minus_passive_usd=by_name,
        active_loss_months=int((active < 0).sum()),
        gross_losing_months_usd=paid_loss.sum(),
        missed_upside_usd=missed.sum(),
        avoided_downside_usd=avoided.sum(),
        risk_status="BLOCKED"
        if a["drift_days"] or a["es_bound_breach_days"]
        else "UNVERIFIED",
        trend=a,
        passive=b,
        monthly_relative_shortfall=-gap.clip(upper=0).sum(),
        monthly_relative_gain=gap.clip(lower=0).sum(),
        factors=factors(panel, bars, root),
    )
