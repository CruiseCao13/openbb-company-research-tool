"""Historical, exploratory views. Never open a forward outcome or modify a seal."""
from fractions import Fraction
from types import SimpleNamespace

import numpy as np
import pandas as pd
import statsmodels.api as sm

from cash import consecutive
from supplements import DIVIDENDS, supplement
from inputs import Blocked, check
from judgment import judge
from panel import connect, session_index
from research.core.activity import activity
from research.core.finance import risk, total_wealth
from research.decision.context import DRIVERS, _values
from research.decision.historical import _case, _policy
from research.decision.review import compare
from research.valuation.model import _estimate, _read
from research.valuation.pricing import DRAWS, SEED


def interval(values, lags):
    fit = sm.OLS(values, np.ones(len(values))).fit(
        cov_type="HAC", cov_kwds={"maxlags": lags, "use_correction": True})
    return dict(mean=float(fit.params[0]), ci95=fit.conf_int()[0].tolist(),
                n=len(values), hac_lags=lags)


def identity(db, symbol, day):
    docs = db.execute("""
        select f.*, c.share_date, c.cover_shares
        from filings f left join covers c using (cik, accession)
        where f.form='10-K' and f.ticker=? and f.filed < ? and f.accepted < ?
        order by f.filed desc
    """, [symbol, day, day]).df()
    check(len(docs) and docs.cik.nunique() == 1, "Missing or ambiguous dated 10-K identity")
    doc = docs.iloc[0]
    check((docs.filed == doc.filed).sum() == 1 and doc.cover_shares > 0
          and doc.period <= doc.share_date <= doc.filed, "Missing or ambiguous share cover")
    # These are issuer/title links, not a certified price-to-security mapping.
    ids = db.execute("""
        select cusip, class, max(period), max(filed), count(distinct cik)
        from holdings where upper(trim(issuer)) = upper(rtrim(?, '.'))
        and class='COM' and share_type='SH' and put_call is null and form='13F-HR'
        and period::date >= ?::date - 185 and period <= filed and filed::date < ?
        and shares::double > 0 and length(cusip)=9 group by cusip,class
    """, [doc["name"], day, day]).fetchall()
    check(len(ids) == 1 and ids[0][4] >= 2, "No unique recent common issue from two 13F managers")
    cusip, kind, period, filed, count = ids[0]
    link = dict(ticker=symbol, cik=doc.cik, cusip=cusip, share_class=kind,
                security_id=f"provisional:{doc.cik}:{cusip}", accession=doc.accession)
    return doc, link, dict(**link, issuer=doc["name"], managers=count, latest_period=period,
                           latest_report=filed, cover_date=doc.share_date,
                           cover_shares=doc.cover_shares, certified=False)


def splits(db, ticker):
    rows = db.execute("""select report_date, split_factor from splits
        where symbol=? order by report_date""", [ticker]).fetchall()
    factors = {}
    for day, ratio in rows:
        stamp = pd.Timestamp(day)
        factor = Fraction(ratio.replace(":", "/"))
        check(stamp not in factors and factor > 0, "Ambiguous split")
        factors[stamp] = factor
    return factors


def scale(factors, start, end=None):
    value = Fraction(1)
    for stamp, ratio in factors.items():
        if start < stamp and (end is None or stamp <= end):
            value *= ratio
    return float(value)


def quotes(db, link, days, factors):
    ticker, day = link["ticker"], days[-1]
    query = """ from {} where symbol=? and report_date between ? and ? order by 1"""
    args = [ticker, str(days[0].date()), str(day.date())]
    prices = db.execute(
        'select report_date::date as day, "close"::double as close, volume::double as volume'
        + query.format("quotes"), args).df().set_index("day")
    check(prices.index.as_unit("ns").equals(days.as_unit("ns")),
          "Missing, duplicate or off-calendar price in the 254-close lookback")
    prices.index = days
    # Undo vendor rescaling. Later split factors are units only, never features.
    normalizer = scale(factors, day)
    prices.close *= normalizer
    prices.volume /= normalizer
    prices["split_ratio"] = 1.0
    prices["dividend"] = 0.0
    events = db.execute("select report_date, amount::double" + query.format("dividends"), args).fetchall()
    check(len(events) == len(dict(events)), "Ambiguous distribution date")
    adjustments = []
    for date, raw in events:
        stamp = pd.Timestamp(date)
        check(stamp in days and raw is not None and raw >= 0, "Invalid dividend event")
        if raw == 0:
            check((ticker, link["cik"], link["cusip"]) == ("NVDA", "0001045810", "67066G104")
                  and date in DIVIDENDS, "Unresolved zero dividend on " + date)
            declared, source = DIVIDENDS[date]
            amount = declared / scale(factors, stamp, day)
            adjustments.append(dict(date=date, raw=raw, declared=declared, source=source, amount=amount))
        else:
            amount = raw * normalizer
        prices.at[stamp, "dividend"] = amount
    wealth = total_wealth(prices, basis="split_adjusted")
    return prices, wealth, dict(price_multiplier=normalizer, corrections=adjustments,
                                dividend_count=len(events), basis="signal-date USD per share")


def market_inputs(db, days, prices, wealth):
    ff = db.execute("""select date as day, "Mkt-RF"+RF as market_return, RF as rf
                       from ff_ff5_daily where date between ? and ? order by date""",
                    [days[-126], days[-1]]).df()
    ff.day = ff.day.dt.as_unit("ns")
    check(pd.DatetimeIndex(ff.day).equals(days[-126:].as_unit("ns"))
          and np.isfinite(ff[["market_return", "rf"]]).all().all(), "Incomplete benchmark")
    market = np.r_[1., (1 + ff.market_return).cumprod()]
    levels = pd.DataFrame(dict(stock=wealth.iloc[-127:], market=market))
    summary = risk(levels, sessions=levels.index)
    active = wealth.pct_change(fill_method=None).tail(126).to_numpy() - ff.market_return.to_numpy()
    return ff, dict(risk=summary, activity=activity(prices, wealth), daily_excess=interval(active, 5))


def company(db, issuers, ticker, dates, i, result):
    day = dates[i]
    days = dates[i-253:i+1]
    doc, link, result["identity"] = identity(db, ticker, day)
    check(doc.cik in issuers, "No annual drivers for this issuer")
    history = consecutive(issuers[doc.cik], day).copy()
    check(not history.empty and history.iloc[-1].accession == doc.accession
          and history.iloc[-1].fiscal_end == doc.period and history.iloc[-1].filed == doc.filed,
          "10-K expired, amended or unmatched at signal close")
    check(0 < (day - doc.period).days < 364, "Stale 10-K for FY+2 horizon")
    result["statement_inputs"] = supplement(ticker, history)
    factors = splits(db, ticker)
    unit = scale(factors, doc.period, day)
    cur = history.iloc[-1]
    check(cur.shares > 0 and 0.95 <= (cur.shares * scale(factors, doc.period, doc.share_date)
                                    / doc.cover_shares) <= 1.05, "Unreconciled share count")
    result["fiscal_shares"] = cur.shares
    history.loc[history.index[-1], "shares"] = cur.shares * unit
    result["share_multiplier"] = unit
    result["filing"] = dict(fiscal_end=doc.period, accepted=doc.accepted, filed=doc.filed,
                            available_from=cur.available_from, url=doc.filing_url)
    prices, wealth, result["units"] = quotes(db, link, days, factors)
    ff, result["market"] = market_inputs(db, days, prices, wealth)
    result["price"] = price = float(prices.close.iloc[-1])
    check(cur.cfo > cur.capex >= 0, "Missing or nonpositive annual operating cash less capex")
    row = SimpleNamespace(**link, day=day, archive_close=price, price=price, as_of=dates[i+1])
    daily = pd.DataFrame(dict(day=days, security_id=row.security_id, archive_adjusted=wealth.to_numpy()))
    db.register("daily", daily)
    shocks = np.random.default_rng(SEED).triangular(-1., 0., 1., DRAWS)
    estimate, scenarios = _estimate(db, row, history, shocks)
    result.update(estimate=estimate, scenarios=scenarios, draws=DRAWS, seed=SEED)
    check(estimate["status"] != "unpriced", "No bounded DCF path: " + estimate["capital_status"])
    risk_rows = pd.DataFrame(dict(day=days.as_unit("ns"), **link, class_match=link["share_class"] == "COM",
                                  observed_on=day, stock_return=wealth.pct_change(fill_method=None).to_numpy(),
                                  dollars=(prices.close * prices.volume).to_numpy()))
    case = _case(row, risk_rows.tail(127), ff, dates[i+22], _policy())
    evidence = dict(issue=case.issue, cik=case.cik, accession=case.accession,
                    observed_on=case.observed_on, filing_available_from=str(cur.available_from.date()),
                    blockers=["provisional_identity", "unverified_price_lineage",
                              "incomplete_exit_history", "assumed_scenarios_and_costs"],
                    auxiliary=["dividend_precision_limited", "principal_cash_flow_proxy"],
                    for_ownership=[], against_ownership=[])
    if result["units"]["corrections"]:
        evidence["auxiliary"].append("issuer_dividend_correction")
    if any(s["field"] == "capex" for s in result["statement_inputs"]):
        evidence["auxiliary"].append("capex_includes_intangibles")
    _values(case, pd.Series(estimate), {k: estimate[k] for k in DRIVERS}, evidence)
    record = compare(case, evidence)
    result.update(record=record, judgment=judge(record, case.probability_radius),
                  budgets=case.budgets, opening=case.current)


def run(inputs, tickers, as_of):
    dates = session_index()
    day = pd.Timestamp(as_of)
    check(day in dates, "Outside 2010–2021 archive or not an XNYS session")
    i = dates.get_loc(day)
    check(253 <= i < len(dates)-22, "Need 254 prior closes and 22 calendar sessions ahead")
    issuers = _read(inputs.checkpoint("fundamentals") / "drivers.parquet")
    market = inputs.checkpoint("market")
    rows = []
    with connect() as db:
        db.register("calendar", pd.DataFrame(dict(day=dates[:i+1])))
        for name, path in (("filings", inputs.checkpoint("archive") / "filings.parquet"),
                           ("covers", market / "cover.parquet"),
                           ("ff_ff5_daily", market / "factors.parquet")):
            db.read_parquet(str(path)).create_view(name)
        for name, filename in (("quotes", "prices"), ("dividends", "dividend_events"),
                               ("splits", "split_events")):
            path = inputs.raw("yahoo-finance-data/stock_" + filename + ".parquet")
            db.read_parquet(str(path)).create_view(name)
        source = inputs.raw("sec-13f-holdings/holdings.csv")
        db.read_csv(str(source), quotechar='"', escapechar='"', header=True,
                    all_varchar=True).create_view("holdings")
        for symbol in tickers:
            item = dict(ticker=symbol, observed_on=as_of)
            try:
                company(db, issuers, symbol, dates, i, item)
            except Blocked as exc:
                item["judgment"] = dict(state="INSUFFICIENT", reason=str(exc))
            rows.append(item)
    return rows
