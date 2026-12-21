"""Curated adverse cases, not a universe or a tradable security master.

Issuers' 8-K, 10-Q and 10-K filings give effective or retrospective dates.
accepted_utc is when this specific evidence was accepted, possibly much later.
No Form 25 timestamp is silently treated as the final trading day. Original
venue and ticker label an issue, including subsequent OTC/cancellation events.
A targeted case has no inferred return or execution price. Never join by
symbol alone or reuse a predecessor's ID after a cancellation.
"""

import csv
import hashlib
import json
from datetime import date, datetime
from pathlib import Path
import re

CSV = Path(__file__).with_name("events.csv")
TYPES = {
    "acquisition",
    "chapter11",
    "delisting",
    "delisting_date_disputed",
    "equity_cancelled",
    "listing",
    "otc_transition",
    "suspension",
    "suspension_after_close",
    "symbol_change",
}


def load_events(path=CSV, *, as_of=None):
    """Return dated events known by an aware cutoff or the full audit table."""
    if as_of is not None and as_of.tzinfo is None:
        raise ValueError("timezone required")
    events = []
    seen = set()
    with Path(path).open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            kind = row["event_type"]
            cik = row["cik"]
            issue = row["security_id"]
            if not re.fullmatch(r"\d{10}", cik) or not re.fullmatch(
                f"US-{cik}-COMMON-[0-9]{{2}}", issue
            ):
                raise ValueError("invalid issue/CIK")
            accession = row["accession"]
            expected = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/"
            if not (
                re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession)
                and row["source_url"].startswith(expected)
                and re.fullmatch("[a-f0-9]{64}", row["sha256"])
            ):
                raise ValueError("invalid provenance")
            if kind not in TYPES or bool(row["next_ticker"]) != (
                kind in ("otc_transition", "symbol_change")
            ):
                raise ValueError("invalid event type or alias")
            stamp = datetime.fromisoformat(row["accepted_utc"].replace("Z", "+00:00"))
            when = date.fromisoformat(row["event_date"]) if row["event_date"] else None
            key = (issue, kind, when)
            if (
                key in seen
                or stamp.tzinfo is None
                or (when is None) != (kind == "delisting_date_disputed")
            ):
                raise ValueError("duplicate or invalid date")
            seen.add(key)
            if as_of is not None and (not when or stamp > as_of or when > as_of.date()):
                continue
            events.append(row)
    return events


def verify_capture(folder, path=CSV):
    """Validate the private event request log, bodies and EDGAR acceptance records."""
    root = Path(folder)
    bodies = {}
    accepted = set()
    for line in (root / "manifest.jsonl").read_text().splitlines():
        log = json.loads(line)
        if log.get("status") != 200:
            continue
        url = log["url"]
        local = root / "raw" / hashlib.sha256(url.encode()).hexdigest()
        raw = local.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != log["sha256"] or len(raw) != log["size_bytes"]:
            raise ValueError("tampered SEC response")
        bodies[url] = digest
        if url.startswith("https://data.sec.gov/submissions/"):
            data = json.loads(raw)
            cik = url.split("CIK")[1][:10]
            f = data["filings"]["recent"] if "filings" in data else data
            accepted.update(
                (cik, a, t)
                for a, t in zip(
                    f["accessionNumber"], f["acceptanceDateTime"], strict=True
                )
            )
    records = load_events(path)
    for row in records:
        if (
            bodies.get(row["source_url"]) != row["sha256"]
            or (row["cik"], row["accession"], row["accepted_utc"]) not in accepted
        ):
            raise ValueError("missing filing or acceptance time")
    return len(records)


if __name__ == "__main__":
    import sys

    print(verify_capture(sys.argv[1]), "issuer event records verified")
