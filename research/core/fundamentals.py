"""Date-filtered 10-K features for the pinned USD archive, for retrospective use.

Inputs are a later capture. A filing date proxy is not a vendor vintage or an
intraday dissemination timestamp. No network, database writes or live quotes.
"""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from hashlib import sha256
from math import isfinite
from pathlib import Path
import re


_PINS = {
    "Facts_UsGaap": "a6ab4fef2aaddaa6c9324dadccf80f057e2fcae0d80bdaadf4ed1f2483faed81",
    "EntityCommonStockSharesOutstanding": "667ca18bcb482394336ad504769d7ee78bb39e0de3c2308274bf2df660bb3340",
    "stock_sec_filing": "2bf24992943c6678db5fecef24e59e902895562bb0425247bc0ea26f256b8bdf",
    "stock_split_events": "b94ba18ff77eaf05fee0bdecb402ca9dfafa82f3c2fd546c3f54fce1d7897ff1",
    "stock_prices": "7354781d57f4762a8cbcb0a2efa3a417e1470b3c5eee489276610e3db6997875",
}
_NET = "NetIncomeLoss"
_TOTAL = "ProfitLoss"
_NCI = "NetIncomeLossAttributableToNoncontrollingInterest"


@dataclass(frozen=True)
class _Annual:
    filed: date
    end: date
    accession: str
    fy: int | None = None
    start: date | None = None
    income: float | None = None
    assets: float | None = None
    shares: float | None = None


def _day(value):
    if type(value) is date:
        return value
    if isinstance(value, str) and date.fromisoformat(value).isoformat() == value:
        return date.fromisoformat(value)
    raise ValueError("Expected an ISO date")


def _source(root, manifest, name, *, pins=_PINS):
    folder = "yahoo-finance-data" if name.startswith("stock_") else "edgar_xbrl_companyfacts"
    relative = f"{folder}/{name}.parquet"
    path = Path(root) / relative
    entry = manifest[name]
    if entry["path"] != relative or entry["sha256"] != pins[name] or path.stat().st_size != entry["bytes"]:
        raise ValueError(f"Unexpected source manifest for {name}")
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != pins[name]:
        raise ValueError(f"Archive checksum mismatch for {name}")
    return str(path)


def _cover_shares(cover, end, filed, fy, splits):
    """Express original cover shares in the same units as archive closes."""
    unique = set(cover)
    if len(unique) != 1:
        return None
    when, year, period, unit, count = unique.pop()
    when = _day(when)
    if (year != fy or period != "FY" or unit != "shares" or count is None
            or not isfinite(count) or count <= 0 or int(count) != count
            or not end <= when <= filed):
        return None
    # The pinned close series includes *all* splits through the capture.
    # A 2:1 split halves even earlier stored closes and doubles their units.
    # Exclude an ambiguous cover date instead of guessing pre/post treatment.
    shares = Fraction(int(count))
    if when in splits:
        return None
    for day, factor in splits.items():
        if day > when:
            shares *= factor
    return float(shares)


def _annual(filed, end, accession, claims, cover, splits):
    """Rows must already match CIK, accession, filed date, 10-K and report end."""
    unavailable = _Annual(filed, end, accession)
    if not 0 < (filed - end).days <= 150:
        return unavailable
    fields = defaultdict(set)
    for item, start, fy, period, unit, value in claims:
        if start is not None:
            start = _day(start)
            if not 330 <= (end - start).days <= 380:
                continue  # Exclude quarter-to-date and stub flows.
        if ((item == "Assets") != (start is None) or period != "FY" or unit != "USD"
                or value is None or not isfinite(value) or not re.fullmatch(r"[0-9]{4}", str(fy))):
            return unavailable
        fields[item].add((start, int(fy), value))
    if "Assets" not in fields or any(len(group) != 1 for group in fields.values()):
        return unavailable
    values = {key: next(iter(group)) for key, group in fields.items()}
    _, fy, assets = values.pop("Assets")
    if assets <= 0 or not values or any(row[1] != fy for row in values.values()):
        return unavailable
    if len({row[0] for row in values.values()}) != 1:
        return unavailable
    start = next(iter(values.values()))[0]
    # Some original filings only tag consolidated profit and noncontrolling
    # interests. Never substitute consolidated profit alone for parent income.
    incomes = {values[_NET][2]} if _NET in values else set()
    if _TOTAL in values and _NCI in values:
        incomes.add(values[_TOTAL][2] - values[_NCI][2])
    if len(incomes) != 1:
        return unavailable
    shares = _cover_shares(cover, end, filed, fy, splits)
    return _Annual(filed, end, accession, fy, start, float(incomes.pop()), float(assets), shares)


def load_facts(root, manifest, companies):
    """Read the five pinned, private Parquet inputs. Pass watchlist['companies'].

    The filing index supplies original report periods independently of the
    comparative rows in Companyfacts. A new filing with missing facts blocks
    reuse of the older filing. Amendments are dated exclusion events only.
    """
    import duckdb  # Optional monitor dependency, never required at import.

    ids = [(s, row["cik"]) for s, row in companies.items() if s != "SPY"]
    if (not ids or any(not isinstance(c, str) or not re.fullmatch("[0-9]{10}", c) for _, c in ids)
            or len({c for _, c in ids}) != len(ids)):
        raise ValueError("Expected distinct ten-digit equity CIKs")
    data = {s: {"filings": [], "amendments": [], "prices": {}} for s, _ in ids}
    claims, covers, splits = defaultdict(list), defaultdict(list), defaultdict(dict)
    with duckdb.connect(":memory:", config={"threads": 2, "memory_limit": "600MB"}) as db:
        db.execute("CREATE TABLE ids(symbol VARCHAR, cik VARCHAR)")
        db.executemany("INSERT INTO ids VALUES (?, ?)", ids)
        for name in _PINS:
            db.read_parquet(_source(root, manifest, name)).create_view(name)
        filings = db.execute("""
            SELECT DISTINCT symbol, filing_date, report_date, accession_number, form_type
            FROM stock_sec_filing JOIN ids USING (symbol, cik)
            WHERE form_type IN ('10-K', '10-K/A') AND filing_date >= '2009-01-01'
            ORDER BY symbol, filing_date, report_date, accession_number
        """).fetchall()
        for sym, acc, filed, end, *row in db.execute("""
            SELECT symbol, accn, filed, "end", item, start, fy, fp, unit_type, val_dec
            FROM Facts_UsGaap JOIN ids ON substr(source_folder, 4, 10) = cik
            WHERE form = '10-K' AND filed >= '2009-01-01'
              AND item IN (SELECT unnest(?))
        """, [["Assets", _NET, _TOTAL, _NCI]]).fetchall():
            claims[sym, acc, filed, end].append(tuple(row))
        for sym, acc, filed, *row in db.execute("""
            SELECT symbol, accn, filed, "end", fy, fp, unit, val_dec
            FROM EntityCommonStockSharesOutstanding JOIN ids ON substr(source_folder, 4, 10) = cik
            WHERE form = '10-K' AND filed >= '2009-01-01'
        """).fetchall():
            covers[sym, acc, filed].append(tuple(row))
        for sym, when, factor in db.execute("""
            SELECT symbol, report_date, split_factor FROM stock_split_events JOIN ids USING (symbol)
            WHERE report_date >= '2008-01-01'
        """).fetchall():
            when = _day(when)
            if when in splits[sym] or not re.fullmatch("[1-9][0-9]*:[1-9][0-9]*", factor):
                raise ValueError("Ambiguous split record")
            splits[sym][when] = Fraction(*map(int, factor.split(":")))
        for sym, day, close in db.execute("""
            SELECT symbol, report_date, "close" FROM stock_prices JOIN ids USING (symbol)
            WHERE report_date >= '2009-01-01'
        """).fetchall():
            prices = data[sym]["prices"]
            if day in prices:
                raise ValueError("Duplicate archival close")
            prices[day] = float(close) if close is not None else None
    for sym, filed, end, acc, form in filings:
        if form == "10-K/A":
            data[sym]["amendments"].append((_day(filed), _day(end)))
            continue
        report = _annual(_day(filed), _day(end), acc, claims[sym, acc, filed, end],
                         covers[sym, acc, filed], splits[sym])
        data[sym]["filings"].append(report)
    return data


def features(facts, ticker, origin, close):
    """Return decimal ratios using only filings dated strictly before origin.

    fundamental is the annual change in net income / year-end total assets.
    valuation is parent net income / (10-K cover shares × origin close).
    This approximate earnings yield uses stale shares and is not diluted EPS.
    Only the unmodified split-adjusted USD archive close is eligible.
    """
    day = _day(origin)
    result = dict(fundamental=None, valuation=None, filed=None)
    if ticker not in facts:
        return result
    series = facts[ticker]
    reports = [r for r in series["filings"] if r.filed < day]
    if not reports:
        return result
    current = reports[-1]
    amended = {end for filed, end in series["amendments"] if filed < day}
    if (current.income is None or current.end in amended or (day - current.filed).days > 400
            or (day - current.end).days > 500
            or any(r.end >= current.end or r.filed == current.filed for r in reports[:-1])):
        return result
    result["filed"] = current.filed.isoformat()
    if (current.shares and close is not None and not isinstance(close, (bool, str))
            and isfinite(close) and close > 0 and float(close) == series["prices"].get(day.isoformat())):
        result["valuation"] = current.income / (current.shares * float(close))
    if len(reports) >= 2:
        prior = reports[-2]
        if (prior.income is not None and prior.end not in amended and current.fy == prior.fy + 1
                and (current.start - prior.end).days == 1 and prior.filed < current.filed
                and not any(r.end >= prior.end or r.filed == prior.filed for r in reports[:-2])):
            result["fundamental"] = current.income / current.assets - prior.income / prior.assets
    return result
