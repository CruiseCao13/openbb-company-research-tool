"""EXP-001A: offline MSFT dividend amount audit on the original EXP-001 archive.

Run: python research/experiments/msft_dividends.py /path/to/first-us-snapshot-2020-2024
Tests: python -m doctest research/experiments/msft_dividends.py

Reference: Microsoft FY2024 10-K, Note 16, FY2023/24 declaration cohorts.
https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm

Manually transcribed record dates and per-share USD from the pinned filing.
Use the existing yfinance snapshot and standard-library Decimal for exact
comparisons. No new parser, network requests, calendar or return model.
Zero or one calendar day before record is a candidate window specific to
this sample, never a rule for inferring ex-dates. Check for unexpected
dividends between the first and last windows, including duplicates.
This retrospective check cannot certify dates, quotes or total returns.
"""
import json
import sys
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

DIGESTS = {
    "MSFT_sec_10k.html": "2cc3cf64031667c6a469c6fa633d05e25ee3bdc9ebf78c0bedfa99d73bfbead2",
    "MSFT_sdk.json": "bea6cdafdeb37d05e02e0e6075376bb4a516459f5e11f18ded7112abd8a3ae7b",
}
RECORDS = [
    ("2022-11-17", "0.68"), ("2023-02-16", "0.68"),
    ("2023-05-18", "0.68"), ("2023-08-17", "0.68"),
    ("2023-11-16", "0.75"), ("2024-02-15", "0.75"),
    ("2024-05-16", "0.75"), ("2024-08-15", "0.75"),
]


def compare(rows):
    """Synthetic regression cases.

    >>> sample = [{"date": d, "dividend": Decimal(v)} for d, v in RECORDS]
    >>> compare(sample)["amounts_match"]
    True
    >>> compare(sample[:-1])["amounts_match"]
    False
    >>> compare(sample + sample[:1])["amounts_match"]
    False
    >>> compare(sample + [{"date": "2023-01-10", "dividend": 1}])["amounts_match"]
    False
    >>> compare(sample[1:] + [{"date": "2022-11-16", "dividend": 0.69}])["amounts_match"]
    False
    """
    events = []
    for row in rows:
        day = date.fromisoformat(row["date"])
        amount = row["dividend"]
        if type(amount) not in (int, float, Decimal):
            raise ValueError("invalid dividend")
        value = Decimal(str(amount))
        if not value.is_finite() or value < 0:
            raise ValueError("invalid dividend")
        if value and "2022-11-16" <= day.isoformat() <= "2024-08-15":
            events.append((day, value))
    checks = []
    for record, amount in RECORDS:
        end = date.fromisoformat(record)
        candidates = [(d.isoformat(), str(v)) for d, v in events
                      if end - timedelta(days=1) <= d <= end]
        checks.append({"record_date": record, "issuer_usd": amount,
                       "vendor_candidates": candidates,
                       "matched": len(candidates) == 1 and Decimal(candidates[0][1]) == Decimal(amount)})
    extras = [str(day) for day, _ in events if not any(
        0 <= (date.fromisoformat(d) - day).days <= 1 for d, _ in RECORDS)]
    return {"amounts_match": not extras and all(c["matched"] for c in checks),
            "checks": checks, "unexpected_dates": extras,
            "ex_dates_verified": False, "action": "NO_ACTION"}


def run(folder):
    data = {}
    for name, expected in DIGESTS.items():
        raw = (folder / name).read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError(f"not the original EXP-001 input: {name}")
        data[name] = raw
    return compare(json.loads(data["MSFT_sdk.json"], parse_float=Decimal))


if __name__ == "__main__":
    result = run(Path(sys.argv[1]))
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["amounts_match"] else 1)
