"""SEC 13F historical balance panel, limited to CIK 102909, 2014-2019."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import re
import json
from hashlib import sha256
import time
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
import pandas as pd

BASE = "https://data.sec.gov/submissions/"
HEADER = BASE + "CIK0000102909.json"


def now():
    return datetime.now(timezone.utc).isoformat()


class Archive:
    def __init__(self, root, contact=None, offline=False):
        self.offline = offline
        self.root = Path(root)
        self.root.mkdir(exist_ok=True, parents=True)
        self.contact = contact
        self.last = 0

    def get(self, name, url):
        path = self.root / name
        log = path.with_suffix(path.suffix + ".request.json")
        if path.exists():
            data = path.read_bytes()
            info = json.loads(log.read_text())
            if info["url"] != url or sha256(data).hexdigest() != info["sha256"]:
                raise ValueError("changed archive " + name)
            return data
        if self.offline:
            raise FileNotFoundError(name)
        if not self.contact:
            raise ValueError("Identify SEC requests with --contact")
        time.sleep(max(0.0, 1.1 + self.last - time.monotonic()))
        self.last = time.monotonic()
        info = dict(method="GET", url=url, requested=now())
        try:
            req = Request(
                url, headers={"User-Agent": self.contact} if self.contact else {}
            )
            with urlopen(req, timeout=25) as r:
                body = r.read()
                info.update(
                    status=r.status,
                    final_url=r.url,
                    bytes=len(body),
                    sha256=sha256(body).hexdigest(),
                    etag=r.headers.get("ETag"),
                    modified=r.headers.get("Last-Modified"),
                )
            path.write_bytes(body)
            print(name, len(body), flush=True)
            return body
        except Exception as e:
            info.update(status=getattr(e, "code", None), error=type(e).__name__)
            raise
        finally:
            info["finished"] = now()
            log.write_text(json.dumps(info, indent=2) + "\n")


def filings(archive):
    issuer = json.loads(archive.get("issuer.json", HEADER))
    if int(issuer["cik"]) != 102909:
        raise ValueError("unexpected CIK")
    output = {}
    for f in issuer["filings"]["files"]:
        if f["filingFrom"] > "2020-06-30" or f["filingTo"] < "2014-04-01":
            continue
        name = f["name"]
        if not re.fullmatch(r"CIK0000102909-submissions-\d+.json", name):
            raise ValueError(name)
        rows = json.loads(archive.get(name, BASE + name))
        for i, form in enumerate(rows["form"]):
            day = rows["reportDate"][i]
            if (
                form not in ("13F-HR", "13F-HR/A")
                or not "2014-01-01" <= day < "2020-01-01"
            ):
                continue
            ts = rows["acceptanceDateTime"][i]
            stamp = datetime.fromisoformat(ts)
            if stamp.tzinfo is None or stamp.date().isoformat() <= day:
                raise ValueError("invalid acceptance")
            accession = rows["accessionNumber"][i]
            output[accession] = dict(
                quarter_end=day, accepted=ts, accession=accession, form=form
            )
    return sorted(output.values(), key=lambda d: d["quarter_end"])


def table(archive, row):
    a = row["accession"]
    location = "/Archives/edgar/data/102909/" + a.replace("-", "") + "/"
    base = "https://www.sec.gov"
    idx = archive.get(a + ".html", base + location + a + "-index.html").decode()
    candidates = set(
        x
        for x in re.findall('href="([^"]+xml)"', idx, re.I)
        if x.startswith(location)
        and not "/" in x[len(location) :]
        and not "primary_doc" in x.lower()
    )
    if len(candidates) != 1:
        raise ValueError(str(candidates))
    return archive.get(a + ".xml", base + next(iter(candidates)))


def parse_table(payload, filing, header):
    """Original 13F only. Historical dollar amounts in these filings are thousands."""
    accepted = pd.Timestamp(filing["accepted"])
    quarter = pd.Timestamp(filing["quarter_end"])
    if (
        accepted.tz is None
        or accepted.date() <= quarter.date()
        or filing["form"] != "13F-HR"
    ):
        raise ValueError("invalid filing metadata")
    if not 2014 <= quarter.year <= 2019 or not quarter.is_quarter_end:
        raise ValueError("not in panel")
    eastern = accepted.tz_convert("America/New_York").strftime("%Y-%m-%d %H:%M:%S")
    if (
        eastern not in header
        or "0000102909" not in header
        or quarter.date().isoformat() not in header
    ):
        raise ValueError("SEC acceptance or report date mismatch")
    buf = []
    for x in ET.fromstring(payload):
        if (
            x.find("{*}putCall") is not None
            or x.findtext(".//{*}sshPrnamtType") != "SH"
        ):
            continue
        cusip = x.findtext("{*}cusip").strip().upper()
        cls = x.findtext("{*}titleOfClass").strip()
        if not re.fullmatch(r"[A-Z0-9]{9}", cusip):
            continue
        shares = int(x.findtext(".//{*}sshPrnamt"))
        value = int(x.findtext("{*}value")) * 1000
        if shares < 0 or value < 0:
            raise ValueError("negative long holding")
        buf.append((cusip, x.findtext("{*}nameOfIssuer").strip(), cls, shares, value))
    if not buf:
        raise ValueError("missing holdings")
    data = pd.DataFrame(
        buf, columns=["cusip", "issuer", "share_class", "shares", "value_usd"]
    )
    grouped = data.groupby(["cusip", "issuer", "share_class"], as_index=False)[
        ["shares", "value_usd"]
    ].sum()
    return grouped[(grouped.shares > 0) & (grouped.value_usd > 0)].assign(
        quarter_end=quarter,
        accepted=accepted.tz_convert("UTC"),
        accession=filing["accession"],
    )


def normalize(name):
    """Conservative exact match after punctuation, legal suffix and common abbreviation normalization."""
    tokens = re.findall(
        r"[A-Z0-9]+", re.sub(r"/[A-Z]{2}/?$", "", str(name).upper().strip())
    )
    synonyms = {
        "LABORATORIES": "LABS",
        "INTERNATIONAL": "INTL",
        "INDUSTRIES": "INDS",
        "INCORPORATED": "INC",
        "COMPANY": "CO",
        "CORPORATION": "CORP",
        "LIMITED": "LTD",
        "TECHNOLOGIES": "TECHS",
        "HOLDINGS": "HLDGS",
        "AND": "",
    }
    words = [synonyms.get(t, t) for t in tokens]
    while words and words[-1] in ("NEW", "INC", "CO", "CORP", "LTD", "PLC", "DEL", ""):
        words.pop()
    return "".join(words)


def link(holdings, identities, quotes):
    """Conservative candidate-links only. Do not infer absent positions as sales."""
    import duckdb

    ids = identities[
        [
            "security_id",
            "ticker",
            "cik",
            "name",
            "start_date",
            "end_date",
            "available_after",
            "collision",
            "period",
        ]
    ].copy()
    for col in ["start_date", "end_date", "available_after", "period"]:
        ids[col] = pd.to_datetime(ids[col]).dt.tz_localize(None)
    ids["key"] = ids["name"].map(normalize)
    ids = ids[~ids.ticker.isin(["AAPL", "MSFT", "NVDA"])].dropna(
        subset=["security_id", "name", "cik"]
    )
    h = holdings.copy()
    h["key"] = h.issuer.map(normalize)
    h = h[~h.duplicated(["quarter_end", "cusip"], keep=False)]
    h = h[~h.duplicated(["quarter_end", "key"], keep=False) & (h.key != "")]
    with duckdb.connect() as db:
        db.read_parquet(str(quotes)).create_view("quote")
        dates = db.sql("""select max(date) as date,
           cast(date_trunc('quarter',date)+interval '3 months'-interval '1 day' as date) as quarter_end
           from quote where year(date) between 2014 and 2019 group by 2""").df()
        db.register("dates", dates)
        prices = db.sql("""select q.ticker,q.date,q.close,d.quarter_end from quote q join dates d
                         on q.date=d.date where q.close>0 and date_diff('day',q.date,d.quarter_end)<=5""").df()
    combined = []
    for day, balance in h.groupby("quarter_end"):
        known = ids[
            (ids.start_date <= day)
            & ((ids.end_date >= day) | ids.end_date.isna())
            & (ids.available_after < day)
        ]
        known = known[
            known.available_after
            == known.groupby("security_id").available_after.transform("max")
        ]
        known = known[
            ~known.duplicated("security_id", False) & ~known.duplicated("key", False)
        ]
        known = known[~known.duplicated("ticker", False)]
        known = known[
            (known.collision == False) & (day - known.period).dt.days.between(0, 550)
        ]
        match = balance.merge(known, on="key", validate="one_to_one")
        match = match.merge(
            prices[prices.quarter_end == day],
            on=["ticker", "quarter_end"],
            validate="one_to_one",
        )
        match["mark_error_usd"] = (match.value_usd / match.shares - match.close).abs()
        combined.append(match[match.mark_error_usd <= 0.02])
    if not combined:
        raise ValueError("no quarters")
    panel = pd.concat(combined, ignore_index=True).sort_values(
        ["security_id", "quarter_end"]
    )
    return differences(panel)


def differences(panel):
    out = panel.sort_values(["security_id", "quarter_end"]).copy()
    group = out.groupby(["security_id", "cik", "cusip", "share_class"])
    dt = out.quarter_end - group.quarter_end.shift()
    good = (dt.dt.days.between(89, 92)) & (group.accepted.shift() < out.accepted)
    # Treat the first amendment to either period as expiry, never backfill it.
    out["valid_until"] = pd.concat(
        [out.original_expires, group.original_expires.shift()], axis=1
    ).min(axis=1)
    good &= out.valid_until.isna() | (out.accepted < out.valid_until)
    out["share_delta_pct"] = (out.shares / group.shares.shift() - 1).where(good)
    return out


def build(root, ids=None, quotes=None, contact=None, offline=False):
    output = Path(root)
    archive = Archive(output / "capture", contact, offline)
    schedule = filings(archive)
    (archive.root / "schedule.json").write_text(json.dumps(schedule, indent=2) + "\n")
    tables = []
    failures = []
    for row in schedule:
        if row["form"] != "13F-HR":
            continue
        a = row["accession"]
        try:
            if offline and not (archive.root / (a + ".xml")).exists():
                raise FileNotFoundError(a)
            data = table(archive, row)
            tables.append(
                parse_table(data, row, (archive.root / (a + ".html")).read_text())
            )
        except (OSError, ET.ParseError, ValueError) as e:
            failures.append([a, type(e).__name__, str(e)])
    if not tables:
        raise ValueError(failures)
    holdings = pd.concat(tables, ignore_index=True)
    if holdings.groupby("quarter_end").accession.nunique().max() > 1:
        raise ValueError("multiple originals")
    expires = {}
    for f in schedule:
        if f["form"] == "13F-HR/A":
            day = pd.Timestamp(f["quarter_end"])
            stamp = pd.Timestamp(f["accepted"])
            expires[day] = min(stamp, expires.get(day, stamp))
    holdings["original_expires"] = pd.to_datetime(
        holdings.quarter_end.map(expires), utc=True
    )
    holdings.to_parquet(output / "holdings.parquet", index=False)
    metadata = [
        dict(file=p.name.removesuffix(".request.json"), **json.loads(p.read_text()))
        for p in sorted(archive.root.glob("*.request.json"))
    ]
    (output / "manifest.json").write_text(json.dumps(metadata, indent=2) + "\n")
    stats = dict(
        periods=len(tables),
        original_rows=len(holdings),
        missing_originals=failures,
        amendments_excluded=[
            x["accession"] for x in schedule if x["form"] == "13F-HR/A"
        ],
    )
    if ids is not None:
        matches = link(holdings, pd.read_parquet(ids), quotes)
        matches.to_parquet(output / "linked.parquet", index=False)
        stats.update(
            candidate_links=len(matches),
            candidate_ids=int(matches.security_id.nunique()),
            adjacent_deltas=int(matches.share_delta_pct.count()),
        )
    (output / "summary.json").write_text(json.dumps(stats, indent=2) + "\n")
    print(stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root")
    parser.add_argument("--ids")
    parser.add_argument("--quotes")
    parser.add_argument("--contact")
    parser.add_argument("--offline", action="store_true")
    build(**vars(parser.parse_args()))
