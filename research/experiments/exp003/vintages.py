"""SEC annual facts with separate economic and observation times."""

from pathlib import Path

import pandas as pd
from research.experiments.exp002 import METRICS
from research.experiments.first_us_dataset import COMPANIES, filings_before

SHARES = "WeightedAverageNumberOfDilutedSharesOutstanding"
TAGS = METRICS + [
    SHARES,
    "Assets",
    "NetIncomeLoss",
    "LongTermDebtCurrent",
    "LongTermDebtNoncurrent",
    "CommercialPaper",
    "StockholdersEquity",
    "CashAndCashEquivalentsAtCarryingValue",
    "ShortTermInvestments",
]


def build(load, root, companies=COMPANIES):
    rows = []
    for ticker, cik in companies.items():
        filings = filings_before(load(ticker + "_sec_submissions.json"), cik)
        data = load(ticker + "_sec_companyfacts.json")
        if str(data["cik"]).zfill(10) != cik:
            raise ValueError("CIK mismatch")
        for tag in TAGS:
            unit = "shares" if tag == SHARES else "USD"
            items = data["facts"]["us-gaap"].get(tag, {}).get("units", {}).get(unit, [])
            for x in items:
                f = filings.get(x["accn"])
                if not f or f["form"] not in ("10-K", "10-K/A"):
                    continue
                if (x["filed"], x["form"]) != (f["filing_date"], f["form"]):
                    continue
                start = x.get("start", x["end"])
                days = (pd.Timestamp(x["end"]) - pd.Timestamp(start)).days
                if days and not 350 <= days <= 380:
                    continue
                if x["end"] > x["filed"]:
                    raise ValueError("future period")
                rows.append(
                    (
                        ticker,
                        cik,
                        tag,
                        unit,
                        start,
                        x["end"],
                        x["val"],
                        x["accn"],
                        x["form"],
                        pd.Timestamp(f["available_at"]),
                    )
                )
    df = pd.DataFrame(
        rows,
        columns=[
            "ticker",
            "cik",
            "tag",
            "unit",
            "begin_date",
            "period",
            "amount",
            "accession",
            "form",
            "accepted",
        ],
    )
    df = df.drop_duplicates()
    if (
        df.duplicated(["ticker", "tag", "period", "accession"]).any()
        or df.isna().any().any()
    ):
        raise ValueError("ambiguous SEC context")
    path = Path(root) / "annual.parquet"
    df.to_parquet(path, index=False)
    return path


def history(db, path):
    db.read_parquet(str(path)).create_view("annual")
    db.execute("""CREATE VIEW versions AS
        SELECT *, lag(amount) OVER w AS prior_amount, row_number() OVER w AS vintage
        FROM annual WINDOW w AS (PARTITION BY cik, tag, unit, begin_date, period
        ORDER BY accepted, accession)""")
    return (
        db.sql("""SELECT count(*) AS facts, count(distinct (ticker,period)) AS periods,
        count(*) filter (where vintage>1) AS repeats,
        count(*) filter (where prior_amount<>amount) AS changes,
        count(*) filter (where form='10-K/A') AS amended_rows FROM versions""")
        .df()
        .iloc[0]
        .to_dict()
    )


def asof(db, cutoff):
    stamp = pd.Timestamp(cutoff)
    if stamp.tzinfo is None:
        raise ValueError("timezone required")
    rows = db.execute(
        """SELECT ticker, period, tag, amount, accepted, accession
      FROM versions WHERE accepted <= ?
      QUALIFY row_number() OVER (PARTITION BY ticker, period, tag
      ORDER BY accepted DESC, accession DESC)=1""",
        [stamp],
    ).df()
    return rows
