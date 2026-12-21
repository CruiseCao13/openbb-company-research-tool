"""As-reported SEC annual + year-to-date bridge for the pinned US panel."""

from datetime import date, timedelta, datetime
import numpy as np
from scipy.optimize import brentq
from .finance import dcf
from research.experiments.first_us_dataset import filings_before, COMPANIES

CFO = "NetCashProvidedByUsedInOperatingActivities"
CAPEX = "PaymentsToAcquirePropertyPlantAndEquipment"
PRODUCTIVE = "PaymentsToAcquireProductiveAssets"


def implied_growth(cash, market_cap, discount, terminal=0.025):
    """Equity cash proxy under zero net borrowing. Not an EV target."""
    if (
        not np.isfinite([cash, market_cap, discount, terminal]).all()
        or market_cap <= 0
        or discount <= terminal
    ):
        raise ValueError("bad valuation inputs")
    if cash <= 0:
        return None

    def gap(g):
        pv, _ = dcf(cash, g, discount, terminal)
        return pv - market_cap

    return float(brentq(gap, -0.99, 3.0)) if gap(-0.99) <= 0 <= gap(3.0) else None


def business(symbol, load, cutoff, price):
    cik = COMPANIES[symbol]
    filings = filings_before(load(symbol + "_sec_submissions.json"), cik)
    filings = {
        k: v
        for k, v in filings.items()
        if datetime.fromisoformat(v["available_at"]) <= datetime.fromisoformat(cutoff)
    }
    document = load(symbol + "_sec_companyfacts.json")
    if str(document["cik"]).zfill(10) != cik:
        raise ValueError("wrong issuer")

    def rows(tag, group="us-gaap", unit="USD"):
        for x in document["facts"][group][tag]["units"][unit]:
            f = filings.get(x["accn"])
            if (
                f
                and (x["form"], x["filed"]) == (f["form"], f["filing_date"])
                and x["end"] <= x["filed"]
            ):
                yield x

    def latest(items):
        return max(items, key=lambda x: (x["end"], filings[x["accn"]]["available_at"]))

    def cite(x):
        return dict(
            accession=x["accn"],
            end=x["end"],
            accepted=filings[x["accn"]]["available_at"],
        )

    def select(tag, doc, start, end):
        found = [
            x["val"]
            for x in rows(tag)
            if x["accn"] == doc["accn"] and x.get("start") == start and x["end"] == end
        ]
        if len(found) != 1 or not np.isfinite(found[0]):
            raise ValueError(f"ambiguous or missing {tag}")
        return found[0]

    def span(x):
        return (date.fromisoformat(x["end"]) - date.fromisoformat(x["start"])).days

    flows = list(rows(CFO))
    annual = latest(
        x for x in flows if x["form"] in ("10-K", "10-K/A") and 350 <= span(x) <= 380
    )
    last = latest(flows)
    terms = [(1, annual)]
    if last["end"] > annual["end"]:
        if date.fromisoformat(last["start"]) != date.fromisoformat(
            annual["end"]
        ) + timedelta(days=1):
            raise ValueError("noncontiguous year-to-date")
        (prior,) = [
            x
            for x in flows
            if x["accn"] == last["accn"]
            and x["start"] == annual["start"]
            and abs(span(x) - span(last)) <= 7
        ]
        terms.extend([(1, last), (-1, prior)])
    capex = PRODUCTIVE if symbol == "NVDA" else CAPEX
    tags = [CFO, capex, "NetIncomeLoss"]
    parts = [
        dict(
            sign=sign,
            start=x["start"],
            **cite(x),
            values={k: select(k, x, x["start"], x["end"]) for k in tags},
        )
        for sign, x in terms
    ]
    cfo, spend, income = [sum(t["sign"] * t["values"][k] for t in parts) for k in tags]
    assets, liabs, cash = [
        select(k, last, None, last["end"])
        for k in (
            "AssetsCurrent",
            "LiabilitiesCurrent",
            "CashAndCashEquivalentsAtCarryingValue",
        )
    ]
    sh = latest(rows("EntityCommonStockSharesOutstanding", "dei", "shares"))
    shares = sh["val"]
    if (
        shares <= 0
        or liabs <= 0
        or spend < 0
        or not np.isfinite([price, shares]).all()
        or price <= 0
    ):
        raise ValueError("invalid bridge")
    market = price * shares
    fcf = cfo - spend
    return dict(
        period=last["end"],
        components=parts,
        capex_tag=capex,
        ttm_cfo=cfo,
        ttm_capex=spend,
        ttm_net_income=income,
        ttm_cash_proxy=fcf,
        conversion=cfo / income if income > 0 else None,
        current_assets=assets,
        current_liabilities=liabs,
        current_ratio=assets / liabs,
        cash=cash,
        cash_to_current_liabilities=cash / liabs,
        shares=shares,
        shares_source=cite(sh),
        market_cap=market,
        earnings_yield=income / market,
        cash_yield=fcf / market,
        implied_five_year_growth={
            str(k): implied_growth(fcf, market, k) for k in (0.08, 0.10, 0.12)
        },
    )
