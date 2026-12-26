"""Normalize local read-only captures with fixed relative names and manifest checks."""
from collections import defaultdict
from datetime import date, timedelta
import hashlib
import json
import math
from pathlib import Path

import duckdb

from .store import append, fingerprint, now

TAGS = {
    "revenue": ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"),
    "income": ("NetIncomeLoss", "ProfitLoss"),
    "operating": ("OperatingIncomeLoss",),
    "interest": ("InterestExpenseNonoperating", "InterestExpenseNonOperating", "InterestExpense", "InterestExpenseDebt"),
    "tax": ("IncomeTaxExpenseBenefit",),
    "pretax": ("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
               "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"),
    "da": ("DepreciationDepletionAndAmortization", "DepreciationAndAmortization"),
    "cfo": ("NetCashProvidedByUsedInOperatingActivities",),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"),
    "dividends": ("PaymentsOfDividends", "PaymentsOfDividendsCommonStock"),
    "repurchases": ("PaymentsForRepurchaseOfCommonStock",),
    "assets": ("Assets",), "equity": ("StockholdersEquity",),
    "current_assets": ("AssetsCurrent",), "current_liabilities": ("LiabilitiesCurrent",),
    "liabilities": ("Liabilities",), "cash": ("CashAndCashEquivalentsAtCarryingValue",),
    "lt_total": ("LongTermDebt",), "lt": ("LongTermDebtNoncurrent",), "current_debt": ("LongTermDebtCurrent",),
    "paper": ("CommercialPaper",), "short_borrowings": ("ShortTermBorrowings",),
    "eps": ("EarningsPerShareDiluted",), "issued": ("ProceedsFromIssuanceOfCommonStock",),
    "borrow": ("ProceedsFromIssuanceOfLongTermDebt",), "repay": ("RepaymentsOfLongTermDebt",)
}
FILES = ("stock_prices", "stock_dividend_events", "stock_split_events", "stock_profile",
         "stock_sec_filing", "daily_treasury_yield", "Facts_UsGaap", "EntityCommonStockSharesOutstanding")


def event(ticker, identifier, kind, published, source, url, facts, occurred=None, uncertainties=None):
    return dict(ticker=ticker, event_id=identifier, event_type=kind, published_at=published,
                event_at=occurred, source=source, source_url=url, verified_facts=facts,
                affected_metrics=[], affected_assumptions=[], supporting_evidence=[],
                contradicting_evidence=[], relationships=[], uncertainties=uncertainties or [])


def filing(db, ticker, cik, acc, form, report, accepted, url):
    if not accepted or accepted[:10] > now()[:10]:
        return
    entity = event(ticker, acc, form, accepted, "SEC EDGAR", url,
                   [dict(accession=acc, cik=cik, form=form, report_period=report)],
                   report, ["filing_metadata_only", "acceptance_time_is_not_proof_of_dissemination"])
    append(db, "events", ticker, acc, entity, "SEC EDGAR", event=report, published=accepted)


def statement(db, ticker, period, acc, filed, facts, source, form="10-K"):
    values, tags, ambiguous = {}, {}, []
    for field, candidates in TAGS.items():
        for item in candidates:
            if item not in facts:
                continue
            if len(facts[item]) != 1:
                ambiguous.append(item)
                break
            tags[field] = item
            values[field] = next(iter(facts[item]))
            break
    if not values:
        return
    # Filed date without an intraday dissemination stamp. Defer to the next UTC day.
    public = (date.fromisoformat(filed) + timedelta(days=1)).isoformat()+"T00:00:00+00:00"
    if public > now():
        return
    append(db, "financial_statements", ticker, form+":"+period,
           dict(period=period, accession=acc, form=form, filed=filed, currency="USD",
                timing="filed_date_proxy", fields=values, tags=tags, ambiguous=ambiguous),
           source, event=period, published=public)


def normalize(db, cursor, identities, source):
    groups = defaultdict(lambda: defaultdict(set))
    for cik, end, acc, filed, item, amount, unit, form in cursor:
        if amount is None or not math.isfinite(float(amount)):
            continue
        if unit != ("USD/shares" if item == "EarningsPerShareDiluted" else "USD"):
            continue
        groups[(filed, end, identities[cik], acc, form)][item].add(float(amount))
    for (filed, end, ticker, acc, form), facts in sorted(groups.items()):
        statement(db, ticker, end, acc, filed, facts, source, form)


def ingest(db, root, cfg, *, as_of=None, manifest=None):
    """Replay a fixed archive only into its own database. Filed dates lack intraday times."""
    today = now()[:10]
    if as_of is not None:
        if date.fromisoformat(as_of).isoformat() != as_of or as_of > today:
            raise ValueError("invalid archive cutoff")
        today = as_of
    companies = cfg["companies"]
    identities = {v["cik"]: k for k, v in companies.items()}
    if len(identities) != len(companies):
        raise ValueError("multiple securities per issuer need explicit share-class handling")
    with duckdb.connect(config={"threads": 2, "memory_limit": "600MB"}) as scan:
        scan.execute("create table ids(symbol varchar,cik varchar)")
        scan.executemany("insert into ids values (?,?)", [(v,k) for k,v in identities.items()])
        failures = {}
        for name in FILES:
            if manifest is not None and name not in manifest:
                continue
            folder = "edgar_xbrl_companyfacts" if name[0].isupper() else "yahoo-finance-data"
            path = Path(root)/folder/(name+".parquet")
            try:
                side = Path(str(path)+".json")
                meta = json.loads(side.read_text()) if manifest is None else manifest[name]
                stat = path.stat()
                signature = fingerprint([stat.st_size, stat.st_mtime_ns, meta["sha256"], companies, as_of]
                                        + ([TAGS] if name == "Facts_UsGaap" else []))
                prior = db.execute("SELECT cursor FROM schedules WHERE name=?", ("archive/"+name,)).fetchone()
                if prior and prior[0] == signature:
                    continue
                with path.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != meta["sha256"]:
                        raise ValueError("manifest checksum")
                scan.read_parquet(str(path)).create_view("capture", replace=True)
                source = folder+"/"+name+"@"+meta["sha256"]
                with db:
                    extract(scan, db, identities, name, source, today)
                    db.execute("INSERT OR REPLACE INTO schedules VALUES (?,NULL,0,?,NULL)",
                               ("archive/"+name, signature))
                    append(db, "monitoring_logs", "_archive", name, dict(file=name, sha256=meta["sha256"],
                           retrieved=meta.get("start"), url=meta.get("url","").split("?")[0]), source)
            except (OSError, ValueError, KeyError, duckdb.Error) as error:
                failures[name] = type(error).__name__ + (":checksum" if "checksum" in str(error) else "")
        return failures


def extract(scan, db, identities, name, source, today):
    start = (date.fromisoformat(today)-timedelta(days=820)).isoformat()
    if name == "Facts_UsGaap":
        cursor = scan.execute("""SELECT cik, "end", accn, filed, item, val_dec, unit_type, form
            FROM capture JOIN ids ON substr(source_folder,4,10)=cik
            WHERE form IN ('10-K','10-Q','10-K/A','10-Q/A') AND filed<? AND "end">=?
              AND (start IS NULL OR (CAST("end" AS DATE)-CAST(start AS DATE)) BETWEEN 330 AND 380
                   OR (form LIKE '10-Q%' AND (CAST("end" AS DATE)-CAST(start AS DATE)) BETWEEN 75 AND 105))
              AND item IN (SELECT unnest(?))""", [today, str(int(today[:4])-6)+"-01-01",
                                                  [t for tags in TAGS.values() for t in tags]])
        normalize(db, cursor.fetchall(), identities, source)
    elif name == "EntityCommonStockSharesOutstanding":
        for cik, end, filed, acc, shares in scan.execute("""SELECT cik, "end", filed, accn, max(val_dec)
            FROM capture JOIN ids ON substr(source_folder,4,10)=cik
            WHERE filed<? AND "end">=? AND unit='shares' AND val_dec>0
            GROUP BY ALL HAVING count(distinct val_dec)=1 ORDER BY filed""", [today, start]).fetchall():
            available = (date.fromisoformat(filed)+timedelta(days=1)).isoformat()+"T00:00:00+00:00"
            if available <= now():
                append(db, "financial_statements", identities[cik], "shares:"+end,
                       dict(form="shares", period=end, filed=filed, shares=float(shares), accession=acc),
                       source, event=end, published=available)
    elif name == "stock_sec_filing":
        for s,cik,acc,form,report,accepted,url in scan.execute("""SELECT symbol, cik, accession_number,
            form_type, report_date, acceptance_date_time, filing_url FROM capture JOIN ids USING(symbol,cik)
            WHERE filing_date>=? AND filing_date<=? AND form_type IN
            ('10-K','10-Q','8-K','6-K','20-F','DEF 14A','SC 13D','S-3','S-4','424B5','10-Q/A','10-K/A')
            ORDER BY acceptance_date_time""", [start, today]).fetchall():
            if str(accepted)[:10] <= today:
                filing(db,s,cik,acc,form,report,accepted,url)
    elif name == "daily_treasury_yield":
        for day, rate in scan.execute("SELECT report_date,bc_3month FROM capture WHERE report_date BETWEEN ? AND ? AND bc_3month IS NOT NULL", [start,today]).fetchall():
            append(db, "macro_data", "US3M", day, dict(value=float(rate), unit="decimal_yield"), source, event=day)
    elif name == "stock_profile":
        for s, sector, industry, day in scan.execute("""SELECT symbol,sector,industry,report_date
            FROM capture JOIN ids USING(symbol) WHERE report_date<=?
            QUALIFY row_number() over(partition by symbol order by report_date desc)=1""",[today]).fetchall():
            append(db,"companies",s,"profile",dict(industry=industry,sector=sector),source,event=day)
    else:
        field = {"stock_prices": '"close",volume', "stock_dividend_events":"amount",
                 "stock_split_events":"split_factor"}[name]
        records = scan.execute(f"""SELECT symbol,report_date,{field} FROM capture JOIN ids USING(symbol)
            WHERE report_date BETWEEN ? AND ? ORDER BY report_date""",[start,today]).fetchall()
        for symbol, day, value, *volume in records:
            if name == "stock_prices":
                if value is None or value <= 0:
                    continue
                append(db,"prices",symbol,day,dict(close=float(value), volume=int(volume[0]) if volume[0] is not None else None,
                       basis="split_adjusted", currency="USD", feed="archive"),source,event=day)
            elif value is not None:
                kind = "dividend" if name == "stock_dividend_events" else "split"
                append(db,"corporate_actions",symbol,kind+":"+day,
                       dict(kind=kind,value=float(value) if kind=="dividend" else str(value),feed="archive"),source,event=day)
