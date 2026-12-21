"""Bounded public feeds. No user URLs, no credentials or unrestricted retries."""
from datetime import datetime, timezone, date
from email.utils import parsedate_to_datetime
import csv
import io
import json
import math
import os
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

from .. import __version__
from .capture import event, filing, TAGS, normalize
from .store import now, append, fingerprint


def fetch(url, *, sec=False):
    agent = f"OpenBBCompanyResearchTool/{__version__}"
    if sec:
        agent = os.environ.get("SEC_USER_AGENT", "")
        if "@" not in agent:
            raise ValueError("SEC_USER_AGENT contact not configured")
    with urlopen(Request(url, headers={"User-Agent":agent}), timeout=15) as response:
        raw = response.read(12_000_001)
    if len(raw) > 12_000_000:
        raise ValueError("response exceeds bound")
    return raw


def news(db, ticker, company):
    params = urlencode(dict(q='"'+company["name"]+'" stock when:7d', hl="en-US", gl="US", ceid="US:en"))
    raw = fetch("https://news.google.com/rss/search?"+params)
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("unsafe XML features")
    found = 0
    for node in ET.fromstring(raw).findall("./channel/item")[:20]:
        title = node.findtext("title", "").strip()
        link = node.findtext("link", "")
        if not title or not link.startswith("https://news.google.com/"):
            continue
        stamp = parsedate_to_datetime(node.findtext("pubDate")).astimezone(timezone.utc).isoformat()
        if stamp > now():
            continue
        eid = fingerprint([ticker, node.findtext("guid") or link])
        body = event(ticker, eid, "headline", stamp, node.findtext("source"), link, [],
                     uncertainties=["unverified_headline", "entity_match_by_search_only", "no_causal_claim"])
        body["headline"] = title[:350]
        append(db, "events", ticker, eid, body, "Google News RSS", published=stamp, quality="UNVERIFIED")
        found += 1
    return found


def treasury(db):
    url = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
           "?data=daily_treasury_yield_curve&field_tdr_date_value="+now()[:4])
    raw = fetch(url)
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("unsafe XML features")
    seen = 0
    for item in ET.fromstring(raw).findall(".//{*}properties"):
        day = date.fromisoformat(item.findtext("{*}NEW_DATE")[:10]).isoformat()
        if day > now()[:10]:
            continue
        for tag,code in (("BC_3MONTH","US3M"),("BC_10YEAR","US10Y")):
            rate = item.findtext("{*}"+tag)
            if rate and math.isfinite(float(rate)):
                append(db,"macro_data",code,day,dict(value=float(rate)/100,unit="decimal_yield",
                       vintage="latest_only"),url,event=day)
                seen += 1
    return seen


def policy(db, speeches=False):
    url = "https://www.federalreserve.gov/feeds/"+("speeches.xml" if speeches else "press_all.xml")
    raw = fetch(url)
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("unsafe XML features")
    seen = 0
    for item in ET.fromstring(raw).findall("./channel/item")[:25]:
        link = item.findtext("link","")
        published = parsedate_to_datetime(item.findtext("pubDate")).astimezone(timezone.utc).isoformat()
        if published > now() or not link.startswith("https://www.federalreserve.gov/"):
            continue
        key = fingerprint(link)
        record = event("US_POLICY",key,"speech" if speeches else "policy_release",published,"Federal Reserve",link,
                       [dict(title=item.findtext("title","")[:280])],uncertainties=["no_company_impact_inferred"])
        append(db,"events","US_POLICY",key,record,url,published=published)
        seen += 1
    return seen


def macro(db):
    raw = fetch("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10")
    series = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    if series[0][-1] != "DGS10":
        raise ValueError("unexpected series")
    count = 0
    for d, amount in series[-260:]:
        if amount in ("", ".") or date.fromisoformat(d).isoformat() > now()[:10]:
            continue
        value = float(amount)/100
        if math.isfinite(value):
            append(db, "macro_data", "DGS10", d, dict(value=value,unit="decimal_yield",
                   vintage="latest_only"), "FRED DGS10", event=d)
            count += 1
    return count


def submissions(db, ticker, company):
    cik = company["cik"]
    response = json.loads(fetch(f"https://data.sec.gov/submissions/CIK{cik}.json", sec=True))
    if str(response["cik"]).zfill(10) != cik:
        raise ValueError("issuer mismatch")
    data = response["filings"]["recent"]
    for i, acc in enumerate(data["accessionNumber"][:40]):
        filing(db,ticker,cik,acc,data["form"][i],data["reportDate"][i],data["acceptanceDateTime"][i],
               f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-','')}")
    return min(40, len(data["accessionNumber"]))


def facts(db, ticker, company):
    cik = company["cik"]
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    doc = json.loads(fetch(url, sec=True))
    if str(doc["cik"]).zfill(10) != cik:
        raise ValueError("issuer mismatch")
    observations = []
    for item in {key for aliases in TAGS.values() for key in aliases}:
        units = doc["facts"].get("us-gaap",{}).get(item,{}).get("units",{})
        for unit, records in units.items():
            for r in records:
                if r["form"] not in ("10-K","10-Q","10-K/A","10-Q/A") or r["end"][:4] < str(int(now()[:4])-6):
                    continue
                if r.get("start"):
                    days = (date.fromisoformat(r["end"])-date.fromisoformat(r["start"])).days
                    if not (330 <= days <= 380 or (r["form"].startswith("10-Q") and 75 <= days <= 105)):
                        continue
                observations.append((cik,r["end"],r["accn"],r["filed"],item,r["val"],unit,r["form"]))
    normalize(db,observations,{cik:ticker},url)
    return len(observations)


def quotes(db, ticker, company):
    params = urlencode(dict(range="2y", interval="1d", events="div,splits"))
    result = json.loads(fetch(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?{params}"))
    chart = result["chart"]["result"][0]
    if chart["meta"]["symbol"] != ticker or chart["meta"]["currency"] != "USD":
        raise ValueError("symbol or currency mismatch")
    values = chart["indicators"]["quote"][0]
    zone = ZoneInfo(chart["meta"]["exchangeTimezoneName"])
    def day(t):
        return datetime.fromtimestamp(t,zone).date().isoformat()
    import exchange_calendars as xc
    import pandas as pd
    today = datetime.now(zone).date().isoformat()
    cal = xc.get_calendar("XNYS")
    pending = cal.is_session(today) and pd.Timestamp.now(tz="UTC") < cal.session_close(today)+pd.Timedelta(minutes=30)
    count = 0
    for t, close, volume in zip(chart["timestamp"], values["close"], values["volume"], strict=True):
        if not close or close <= 0 or not math.isfinite(close):
            continue
        d = day(t)
        body = dict(close=close,volume=volume,basis="split_adjusted",currency="USD",feed="chart")
        # Keep the unfinished session out of the close-to-close series.
        if d > today:
            raise ValueError("future trading date")
        if d == today and pending:
            body["provisional"] = True
            append(db, "prices", ticker, "provisional:"+d, body, "Yahoo delayed chart", event=d)
        else:
            append(db, "prices", ticker, d, body, "Yahoo delayed chart", event=d)
        count += 1
    for action, group in chart.get("events",{}).items():
        if action not in ("dividends", "splits"):
            continue
        for item in group.values():
            kind = "dividend" if action == "dividends" else "split"
            d = day(item["date"])
            append(db,"corporate_actions",ticker,kind+":"+d,
                   dict(kind=kind, value=item["amount"] if action=="dividends" else item["splitRatio"],
                        feed="chart"), "Yahoo delayed chart", event=d)
    return count


def refresh(db, cfg, services):
    """Claim each slot before I/O. Crashes leave a bounded retry deadline."""
    jobs = {"news":news, "quotes":quotes, "filings":submissions, "facts":facts}
    counts = dict(attempts=0, records_seen=0, failed=0, cached=0)
    standalone = {"policy":("US_POLICY",policy), "macro":("DGS10",macro),
                  "speeches":("US_POLICY",lambda conn: policy(conn,True)), "treasury":("UST",treasury)}
    for service in services:
        targets = {standalone[service][0]:{}} if service in standalone else cfg["companies"]
        for symbol, company in targets.items():
            name = f"{service}/{symbol}"
            clock = time.time()
            old = db.execute("SELECT due, failures FROM schedules WHERE name=?", (name,)).fetchone()
            if old and old[0] > clock:
                counts["cached"] += 1
                continue
            failures = old[1] if old else 0
            with db:
                db.execute("INSERT OR REPLACE INTO schedules VALUES(?,?,?,NULL,'incomplete')",
                           (name, clock+600, failures))
            start = now()
            counts["attempts"] += 1
            error, n = None, 0
            try:
                with db:
                    n = standalone[service][1](db) if service in standalone else jobs[service](db, symbol, company)
                if not n:
                    error = "empty_response"
            except HTTPError as exc:
                error = f"HTTP_{exc.code}"
            except (OSError, ValueError, KeyError, IndexError, TypeError, ET.ParseError) as exc:
                error = type(exc).__name__
                if service in ("filings","facts") and "@" not in os.environ.get("SEC_USER_AGENT",""):
                    error = "SEC_contact_missing"
            wait = cfg["minutes"].get(service, 240)*60
            if service == "quotes":
                import exchange_calendars as xc
                import pandas as pd
                market = xc.get_calendar("XNYS")
                moment = pd.Timestamp.now(tz="UTC").floor("min")
                if not market.is_open_on_minute(moment):
                    # Allow the next open to refresh the series. A previous day's
                    # provisional bar is never substituted for a completed close.
                    wait = max(wait, min(12*3600, int((market.next_open(moment)-moment).total_seconds())))
            failures = failures+1 if error else 0
            if error:
                counts["failed"] += 1
                wait = max(wait, min(86400, 900 * 2**min(failures,7)))
            counts["records_seen"] += n
            with db:
                db.execute("UPDATE schedules SET due=?, failures=?, error=? WHERE name=?",
                           (clock+wait, failures, error, name))
                append(db,"monitoring_logs",symbol,name,dict(started=start,provider=service,
                       observations=n, error=error),service,quality="MISSING" if error else "LIMITED")
                if error in ("HTTP_403", "HTTP_429","SEC_contact_missing"):
                    # Shared provider denial. Persist a cooldown for all remaining tickers.
                    for sym in targets:
                        if sym != symbol and not db.execute(
                            "SELECT 1 FROM schedules WHERE name=? AND due>?", (service+"/"+sym,clock)
                        ).fetchone():
                            db.execute("""INSERT INTO schedules VALUES (?,?,?,NULL,?)
                                ON CONFLICT(name) DO UPDATE SET due=max(due,excluded.due),error=excluded.error,
                                failures=excluded.failures""",
                                (service+"/"+sym,clock+wait,failures,"shared_"+error))
                    break
            if service != "macro":
                time.sleep(.45)
    return counts
