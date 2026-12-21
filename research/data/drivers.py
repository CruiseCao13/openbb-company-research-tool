"""Offline SEC annual driver table for the previously captured issuer cohort.

Use as a retrospective, accession-bounded input only. The current SEC
Companyfacts representation and reprocessed FSDS share an upstream. Neither
reconstructs the historical data feed. Wall clocks are FSDS minute precision.
All money fields are nominal USD and shares are fiscal-end common shares.
"""
import argparse
import hashlib
import json
from bisect import bisect_right
from collections import Counter, defaultdict, namedtuple
from datetime import date
from decimal import Decimal
from pathlib import Path

import duckdb
import pandas as pd

FIRST = date(2010, 1, 1)
STOP = date(2022, 1, 1)
BASE = "https://data.sec.gov/api/xbrl/companyfacts/"
# Each alternative is a complete expression. Require agreement across all
# observed alternatives. Never treat an unreported component as zero.
FLOWS = {
    "revenue": (
        "Revenues",
        "SalesRevenueNet",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
    ),
    "operating_income": ("OperatingIncomeLoss",),
    "cfo": ("NetCashProvidedByUsedInOperatingActivities",),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment",),
    "interest": ("InterestExpense",),
    "tax": ("IncomeTaxExpenseBenefit",),
    "pretax": (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    ),
    "net_borrowing": (
        "ProceedsFromRepaymentsOfDebt",
        "ProceedsFromIssuanceOfDebt -RepaymentsOfDebt",
        "ProceedsFromIssuanceOfLongTermDebt -RepaymentsOfLongTermDebt +ProceedsFromRepaymentsOfShortTermDebt",
    ),
}
STOCKS = {
    "cash": ("CashAndCashEquivalentsAtCarryingValue",),
    "shares": ("CommonStockSharesOutstanding",),
    "gross_debt": (
        "DebtLongtermAndShorttermCombinedAmount",
        "DebtCurrent +LongTermDebtNoncurrent",
        "ShortTermBorrowings +LongTermDebt",
        "ShortTermBorrowings +LongTermDebtCurrent +LongTermDebtNoncurrent",
    ),
}
FIELDS = {**FLOWS, **STOCKS}
SIGNED = {
    "OperatingIncomeLoss",
    "NetCashProvidedByUsedInOperatingActivities",
    "IncomeTaxExpenseBenefit",
    *FLOWS["pretax"],
    "ProceedsFromRepaymentsOfDebt",
    "ProceedsFromRepaymentsOfShortTermDebt",
}


def tags(expressions):
    return {t.lstrip("+-") for expr in expressions for t in expr.split()}


def load_company(path):
    receipt = json.loads(path.with_suffix(".json.request.json").read_text())
    body = path.read_bytes()
    source = BASE + path.name
    if (receipt["url"] != source or receipt["final_url"] != source
            or receipt["status"] != 200 or receipt["bytes"] != len(body)
            or receipt["sha256"] != hashlib.sha256(body).hexdigest()):
        raise ValueError(f"unusable receipt for {path.name}")
    doc = json.loads(body, parse_float=Decimal)
    cik = str(doc["cik"]).zfill(10)
    if path.name != f"CIK{cik}.json":
        raise ValueError("issuer mismatch")
    by_accession = defaultdict(list)
    coverage = set().union(*(tags(v) for v in FIELDS.values()))
    for tag in sorted(coverage):
        unit = "shares" if tag == "CommonStockSharesOutstanding" else "USD"
        metadata = doc["facts"]["us-gaap"].get(tag, {})
        for fact in metadata.get("units", {}).get(unit, []):
            if fact["form"] not in ("10-K", "10-K/A") or fact.get("fp") != "FY":
                continue
            if not "2010-01-01" <= fact["filed"] < "2022-01-01":
                continue
            by_accession[fact["accn"]].append((tag, fact))
    return cik, by_accession, receipt


def resolve(field, facts):
    options = []
    for expr in FIELDS[field]:
        if not tags([expr]).issubset(facts):
            continue
        value = Decimal(0)
        for term in expr.split():
            key = term.lstrip("+-")
            if len(facts[key]) != 1:
                return None, "ambiguous", expr
            amount = next(iter(facts[key]))
            if not amount.is_finite() or (key not in SIGNED and amount < 0):
                return None, "invalid", expr
            value += -amount if term.startswith("-") else amount
        options.append((value, expr))
    if not options:
        return None, "missing", None
    if len({v for v, _ in options}) != 1:
        return None, "ambiguous", " | ".join(x for _, x in options)
    value, expr = options[0]
    if field == "shares" and (value <= 0 or value != value.to_integral_value()):
        return None, "invalid", expr
    return float(value), "derived" if " " in expr else "reported", expr


def extract(row, facts):
    # FSDS period ends can be rounded. Use the exact issuer flow dates from
    # this accession, allowing a seven-day crosswalk only for identification.
    if not facts:
        return None, "no_companyfacts"
    if any(f["form"] != "10-K" or f["filed"] != row.filed.isoformat() for _, f in facts):
        return None, "filing_conflict"
    periods = set()
    for tag, fact in facts:
        if not fact.get("start"):
            continue
        start, end = date.fromisoformat(fact["start"]), date.fromisoformat(fact["end"])
        if (364 <= (end - start).days + 1 <= 371
                and abs((end - row.period).days) <= 7 and FIRST <= end < STOP
                and end <= min(row.filed, row.accepted.date())):
            periods.add((start, end))
    if len(periods) != 1:
        return None, "unknown_or_ambiguous_year"
    start, end = periods.pop()
    values = defaultdict(set)
    stock_tags = set().union(*(tags(v) for v in STOCKS.values()))
    for tag, fact in facts:
        required_start = None if tag in stock_tags else start.isoformat()
        if fact["end"] == end.isoformat() and fact.get("start") == required_start:
            values[tag].add(Decimal(fact["val"]))
    record = {"fiscal_start": start, "fiscal_end": end}
    for field in FIELDS:
        amount, status, trace = resolve(field, values)
        record[field] = amount
        record[field + "_status"] = status
        record[field + "_tag"] = trace
    return record, None


def window(row, amendments, sessions, end):
    if not row.eligible_date or not row.accepted or row.registrants != 1:
        return None, "ineligible_clock_or_coregistrant"
    i = bisect_right(sessions, max(row.accepted.date(), row.filed))
    if i == len(sessions):
        return None, "no_eligible_session"
    cuts = []
    for rev in amendments:
        if rev.period is None:
            return None, "undated_amendment"
        if abs((rev.period - end).days) > 7:
            continue
        if not rev.eligible_date or not rev.accepted or rev.accepted <= row.accepted:
            return None, "unresolved_amendment"
        cuts.append((max(rev.accepted.date(), rev.filed), rev.accession))
    first, amendment = min(cuts) if cuts else (None, None)
    j = len(sessions) if first is None else bisect_right(sessions, first)
    if j <= i:
        return None, "empty_interval"
    return {
        "available_from": sessions[i],
        "censor_from": sessions[j] if j < len(sessions) else None,
        "amendment_accession": amendment,
    }, None


def produce(database, documents, output):
    paths = sorted(documents.glob("CIK??????????.json"))
    if not paths:
        raise ValueError("missing Companyfacts snapshot")
    excluded = Counter()
    captures, records = [], []
    with duckdb.connect(str(database), read_only=True) as db:
        sessions = [d for d, in db.execute(
            "select day::date from calendar where day >= '2010-01-01' and day < '2022-01-01' order by day"
        ).fetchall()]
        for path in paths:
            cik, facts, receipt = load_company(path)
            captures.append(receipt)
            rows = db.execute("""
                select cik, accession, form, name, sic, period::date as period,
                       filed::date as filed, accepted, eligible_date, source_quarter,
                       try_cast(nciks as integer) as registrants
                from annual where cik=? and filed >= '2010-01-01' and filed < '2022-01-01'
                order by accepted, accession
            """, [cik])
            Filing = namedtuple("Filing", [col[0] for col in rows.description])
            filings = list(map(Filing._make, rows.fetchall()))
            amendments = [r for r in filings if r.form == "10-K/A"]
            # An amendment visible only in Companyfacts has no independently
            # linked acceptance clock. Do not grant an open-ended interval.
            known = {r.accession for r in amendments}
            unresolved = {
                date.fromisoformat(f["end"])
                for key, items in facts.items() if key not in known
                for _, f in items if f["form"] == "10-K/A"
            }
            for row in filings:
                if row.form != "10-K":
                    continue
                if not row.eligible_date or not row.period or not row.accepted:
                    excluded["invalid_period_or_acceptance"] += 1
                    continue
                data, reason = extract(row, facts.get(row.accession))
                if data is None:
                    excluded[reason] += 1
                    continue
                if data["fiscal_end"] in unresolved:
                    excluded["missing_amendment_clock"] += 1
                    continue
                dates, reason = window(row, amendments, sessions, data["fiscal_end"])
                if dates is None:
                    excluded[reason] += 1
                    continue
                records.append({
                    **row._asdict(), **data, **dates, "companyfacts_url": receipt["url"],
                    "companyfacts_sha256": receipt["sha256"], "retrieved_utc": receipt["finished"],
                })
    if not records:
        raise ValueError("no attributable fiscal years")
    table = pd.DataFrame(records)
    for key in ["accepted", "filed", "period", "available_from", "censor_from", "fiscal_start", "fiscal_end"]:
        table[key] = pd.to_datetime(table[key]).astype("datetime64[ns]")
    unique = ~table.duplicated(["cik", "fiscal_end"], keep=False)
    excluded["multiple_originals"] = int((~unique).sum())
    table = table.loc[unique].sort_values(["cik", "fiscal_end"]).reset_index(drop=True)
    output.mkdir(parents=True, exist_ok=True)
    table.to_parquet(output / "drivers.parquet", index=False)
    (output / "receipts.json").write_text(json.dumps(captures, indent=2) + "\n")
    summary = {
        "source": "SEC Companyfacts US-GAAP plus SEC FSDS original acceptance and 10-K/A cutoffs",
        "population": "Previously selected issuer snapshot, fiscal ends and filings 2010 through 2021",
        "source_issuers": len(paths), "issuers": int(table.cik.nunique()),
        "issuer_years": len(table), "excluded": dict(excluded),
        "observed_amendment_cuts": int(table.censor_from.notna().sum()),
        "different_fsds_period_end": int((table.period != table.fiscal_end).sum()),
        "year_counts": table.fiscal_end.dt.year.value_counts().sort_index().to_dict(),
        "statuses": {f: table[f + "_status"].value_counts().to_dict() for f in FIELDS},
        "policy": "NO_ACTION",
        "limitations": [
            "Common SEC upstream and current representations. Not a contemporaneous feed vintage.",
            "Only amendments covered by annual FSDS can trigger observed expiry. No validity after 2021.",
            "Original reported shares are not split-adjusted for subsequent decisions.",
        ],
    }
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("database", "documents", "output"):
        parser.add_argument(argument, type=Path)
    print(json.dumps(produce(**vars(parser.parse_args())), indent=2))
