"""Capture or replay a private research snapshot. No investment or trading logic."""
from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from importlib.metadata import version
import json
import math
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "providers"))
from calendar_validation import audit_sessions
from history_contract import provider_number
from research.decision_gate import assess_snapshot

START, END = "2020-01-01", "2024-12-31"
ASOF = datetime(2024, 12, 31, 23, 59, 59, tzinfo=ZoneInfo("America/New_York"))
COMPANIES = {"AAPL": "0000320193", "MSFT": "0000789019", "NVDA": "0001045810"}
FIELDS = {"open": "Open", "high": "High", "low": "Low", "close": "Close",
          "volume": "Volume", "adjusted_close": "Adj Close",
          "dividend": "Dividends", "split_ratio": "Stock Splits"}
EVENTS = {
    "AAPL": [("2020-08-31", "split_ratio", 4.0, "https://investor.apple.com/dividend-history/")],
    "MSFT": [("2024-11-21", "dividend", 0.83, "https://news.microsoft.com/source/2024/09/16/microsoft-announces-quarterly-dividend-increase-and-new-share-repurchase-program-3/")],
    "NVDA": [("2021-07-20", "split_ratio", 4.0, "https://s201.q4cdn.com/141608511/files/doc_downloads/doc_faq/08/Investor-NVIDIA-2021-Stock-Split-FAQ-08.9.2021.pdf"),
             ("2024-06-10", "split_ratio", 10.0, "https://www.sec.gov/Archives/edgar/data/1045810/000104581024000113/nvda-20240522.htm")],
}
METRICS = {"RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "NetIncomeLoss",
           "Assets", "NetCashProvidedByUsedInOperatingActivities"}


def save_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")


def fetch(path, url, receipt, agent):
    try:
        with urlopen(Request(url, headers={"User-Agent": agent, "Accept": "*/*"}), timeout=25) as response:
            raw = response.read()
            status = response.status
            content_type = response.headers.get("Content-Type")
        path.write_bytes(raw)
        receipt[path.name] = {"url": url, "kind": "HTTP response body", "status": status,
                              "content_type": content_type, "bytes": len(raw),
                              "sha256": sha256(raw).hexdigest(), "retrieved_at": datetime.now(timezone.utc).isoformat()}
        return raw
    except Exception as exc:
        receipt[path.name] = {"url": url, "error": f"{type(exc).__name__}: {exc}"}
        return None


def chart_url(symbol):
    tz = ZoneInfo("America/New_York")
    begin = int(datetime.combine(date.fromisoformat(START), time.min, tz).timestamp())
    finish = int(datetime.combine(date.fromisoformat(END) + timedelta(days=1), time.min, tz).timestamp())
    params = urlencode({"period1": begin, "period2": finish, "interval": "1d", "events": "div,splits"})
    return f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?{params}"


def decode_chart(raw, symbol):
    data = json.loads(raw)["chart"]["result"][0]
    metadata = data["meta"]
    if metadata["symbol"] != symbol or metadata["currency"] != "USD":
        raise ValueError("unexpected symbol or currency")
    dates = pd.to_datetime(data["timestamp"], unit="s", utc=True).tz_convert("America/New_York").strftime("%Y-%m-%d")
    quote = data["indicators"]["quote"][0]
    adjusted = data["indicators"]["adjclose"][0]["adjclose"]
    rows = [{"date": day, **{key: provider_number(quote[key][i]) for key in ("open", "high", "low", "close", "volume")},
             "adjusted_close": provider_number(adjusted[i]), "dividend": 0.0, "split_ratio": 0.0}
            for i, day in enumerate(dates)]
    by_date = {row["date"]: row for row in rows}
    for kind, field in (("dividends", "dividend"), ("splits", "split_ratio")):
        for event in data.get("events", {}).get(kind, {}).values():
            day = datetime.fromtimestamp(event["date"], ZoneInfo("America/New_York")).date().isoformat()
            if day not in by_date:
                raise ValueError("corporate action outside observed history")
            value = event["amount"] if kind == "dividends" else event["numerator"] / event["denominator"]
            by_date[day][field] = provider_number(value)
    return rows


def sdk_rows(frame):
    return [{"date": str(day.date()), **{key: provider_number(row.get(column)) for key, column in FIELDS.items()}}
            for day, row in frame.iterrows()]


def check_sdk(rows, sdk):
    a = pd.DataFrame(rows).set_index("date")
    b = pd.DataFrame(sdk).set_index("date")
    if not a.index.equals(b.index):
        return {"matched": False, "reason": "date sequence differs"}
    differences = {}
    for field in FIELDS:
        x, y = a[field], b[field]
        if x.isna().any() or y.isna().any():
            return {"matched": False, "reason": f"missing {field}"}
        differences[field] = float((x - y).abs().max())
    # SDK may round floating-point dividend/price fields; no claim of independent vendor.
    matched = all(v <= (1 if k == "volume" else 0.005) for k, v in differences.items())
    return {"matched": matched, "max_abs_difference": differences, "same_upstream": True}


def filings_before(submissions, cik):
    if str(submissions["cik"]).zfill(10) != cik:
        raise ValueError("SEC CIK mismatch")
    recent = submissions["filings"]["recent"]
    available = {}
    for i, accession in enumerate(recent["accessionNumber"]):
        try:
            accepted = datetime.fromisoformat(recent["acceptanceDateTime"][i].replace("Z", "+00:00"))
        except (ValueError, TypeError):
            continue
        if accepted.tzinfo is None or accepted > ASOF or recent["filingDate"][i] > END:
            continue
        form = recent["form"][i]
        if form in ("10-K", "10-Q", "10-K/A", "10-Q/A"):
            available[accession] = {"available_at": accepted.isoformat(), "filing_date": recent["filingDate"][i],
                                    "form": form, "document": recent["primaryDocument"][i]}
    return available


def point_in_time_facts(facts, available, cik):
    if str(facts["cik"]).zfill(10) != cik:
        raise ValueError("SEC company facts CIK mismatch")
    result = []
    excluded = 0
    for metric, info in facts["facts"]["us-gaap"].items():
        if metric not in METRICS:
            continue
        for unit, items in info["units"].items():
            for fact in items:
                accession = fact.get("accn")
                filing = available.get(accession)
                if not filing or fact.get("filed") != filing["filing_date"] or fact.get("end", "9999") > END:
                    excluded += 1
                    continue
                result.append({"metric": metric, "unit": unit, "start": fact.get("start"), "end": fact["end"],
                               "value": fact["val"], "accession": accession, "available_at": filing["available_at"],
                               "form": filing["form"], "filed": filing["filing_date"]})
    return result, excluded


def capture(out, agent):
    import yfinance as yf
    receipt = {}
    for symbol, cik in COMPANIES.items():
        fetch(out / f"{symbol}_yahoo_chart.json", chart_url(symbol), receipt, agent)
        path = out / f"{symbol}_sdk.json"
        try:
            frame = yf.Ticker(symbol).history(start=START, end="2025-01-01", auto_adjust=False,
                                              actions=True, keepna=True, raise_errors=True, timeout=20)
            # Preserve exactly the normalized SDK output used by the adapter; not HTTP bytes.
            save_json(path, sdk_rows(frame))
            receipt[path.name] = {"kind": "SDK row snapshot (not wire response)", "provider": "yfinance",
                                  "version": version("yfinance"), "sha256": sha256(path.read_bytes()).hexdigest(),
                                  "retrieved_at": datetime.now(timezone.utc).isoformat()}
        except Exception as exc:
            receipt[path.name] = {"error": f"{type(exc).__name__}: {exc}"}
        sec = f"https://data.sec.gov/submissions/CIK{cik}.json"
        raw = fetch(out / f"{symbol}_sec_submissions.json", sec, receipt, agent)
        fetch(out / f"{symbol}_sec_companyfacts.json", f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", receipt, agent)
        if raw:
            try:
                filings = filings_before(json.loads(raw), cik)
                annual = max(((acc, f) for acc, f in filings.items() if f["form"] == "10-K"),
                             key=lambda item: item[1]["available_at"])
                acc, filing = annual
                url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{filing['document']}"
                fetch(out / f"{symbol}_sec_10k.html", url, receipt, agent)
            except Exception as exc:
                receipt[f"{symbol}_sec_10k.html"] = {"error": f"{type(exc).__name__}: {exc}"}
        # Independent exchange endpoint attempt; failures retained, no challenge bypass.
        url = f"https://api.nasdaq.com/api/quote/{symbol}/historical?assetclass=stocks&fromdate=2024-12-23&todate=2024-12-31&limit=100"
        fetch(out / f"{symbol}_nasdaq_probe.json", url, receipt, "Mozilla/5.0 OpenBB research verification")
    save_json(out / "manifest.json", {"window": [START, END], "as_of": ASOF.isoformat(), "sources": receipt,
              "versions": {p: version(p) for p in ("pandas", "exchange-calendars", "pyarrow", "yfinance", "pydantic")}})


def replay(out):
    manifest = json.loads((out / "manifest.json").read_text())
    for name, entry in manifest["sources"].items():
        if "sha256" in entry and sha256((out / name).read_bytes()).hexdigest() != entry["sha256"]:
            raise ValueError(f"snapshot checksum mismatch: {name}")
    for package, recorded in manifest["versions"].items():
        if version(package) != recorded:
            raise ValueError(f"snapshot dependency mismatch: {package}")
    results = {}
    for symbol, cik in COMPANIES.items():
        r = {"independently_verified": False, "research_ready": False}
        results[symbol] = r
        try:
            rows = decode_chart((out / f"{symbol}_yahoo_chart.json").read_bytes(), symbol)
            r["sessions"] = audit_sessions(rows, START, END, "XNAS")
            pd.DataFrame(rows).to_parquet(out / f"{symbol}_prices.parquet", index=False)
            r["same_upstream_check"] = check_sdk(rows, json.loads((out / f"{symbol}_sdk.json").read_text()))
            by_date = {row["date"]: row for row in rows}
            r["issuer_event_checks"] = [{"date": day, "field": field, "expected": expected,
                 "actual": by_date.get(day, {}).get(field), "source": url,
                 "matched": by_date.get(day, {}).get(field) is not None and
                     math.isclose(by_date[day][field], expected, rel_tol=0, abs_tol=0.00001)}
                 for day, field, expected, url in EVENTS[symbol]]
        except Exception as exc:
            r["price_error"] = f"{type(exc).__name__}: {exc}"
        try:
            submissions = json.loads((out / f"{symbol}_sec_submissions.json").read_text())
            facts = json.loads((out / f"{symbol}_sec_companyfacts.json").read_text())
            available = filings_before(submissions, cik)
            rows, excluded = point_in_time_facts(facts, available, cik)
            pd.DataFrame(rows).to_parquet(out / f"{symbol}_sec_facts_asof.parquet", index=False)
            annual = max(((acc, f) for acc, f in available.items() if f["form"] == "10-K"),
                         key=lambda item: item[1]["available_at"])
            r["sec"] = {"eligible_filings": len(available), "selected_fact_rows": len(rows),
                        "excluded_fact_rows": excluded, "latest_10k_accession": annual[0],
                        "latest_10k_accepted_at": annual[1]["available_at"],
                        "original_10k_captured": "sha256" in manifest["sources"].get(f"{symbol}_sec_10k.html", {})}
        except Exception as exc:
            r["sec_error"] = f"{type(exc).__name__}: {exc}"
        probe_name = f"{symbol}_nasdaq_probe.json"
        probe = dict(manifest["sources"].get(probe_name, {}))
        try:
            records = json.loads((out / probe_name).read_text())["data"]["totalRecords"]
            probe["quote_records"] = records
            probe["comparison_status"] = "NO_COMPARABLE_ROWS" if records == 0 else "RESPONSE_NOT_VALIDATED"
        except (OSError, ValueError, KeyError, TypeError):
            probe["comparison_status"] = "UNAVAILABLE"
        r["independent_quote_probe"] = probe
        r["limitations"] = ["No independent quote-price comparison certified.",
                            "Issuer events are selected spot checks, not total-return validation.",
                            "Current SEC companyfacts snapshot filtered by acceptance; not a historical vintage or complete PIT database."]
    validation_path = out / "validation.json"
    save_json(validation_path, results)
    gate = assess_snapshot(
        results, symbols=COMPANIES,
        manifest_sha256=sha256((out / "manifest.json").read_bytes()).hexdigest(),
        validation_sha256=sha256(validation_path.read_bytes()).hexdigest(),
    )
    save_json(out / "decision_gate.json", gate)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--user-agent", default="OpenBB Research Tool github.com/CruiseCao13/openbb-company-research-tool",
                        help="Identify research project for source fair access; prefer a contact you authorize.")
    args = parser.parse_args()
    if not args.replay:
        args.out.mkdir(parents=True, exist_ok=False)
        capture(args.out, args.user_agent)
    print(json.dumps(replay(args.out), indent=2))


if __name__ == "__main__":
    main()

