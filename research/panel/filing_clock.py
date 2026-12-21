"""Reconcile paired 10-K submissions against SEC FSDS. Archive audit only.

No intraday trading assumption. The unamended original expires on the first
panel session strictly after both amendment dates. Never backfill a revision.
"""

import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd

MANIFEST_SHA256 = "9352e3a9b8b6d18757105c1b73b7a316abfc172de0b1d6fb8675478dc9126670"
XBRL = "{http://www.xbrl.org/2003/instance}"
FIELDS = {
    "Assets": "assets",
    "NetIncomeLoss": "net_income",
    "NetCashProvidedByUsedInOperatingActivities": "cfo",
    "PaymentsToAcquirePropertyPlantAndEquipment": "capex",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def once(pattern, data):
    matches = re.findall(pattern, data, re.MULTILINE)
    if len(matches) != 1:
        raise ValueError("missing or ambiguous submission field")
    return matches[0].strip().decode("ascii")


def read_header(data):
    head, sep, _ = data[:100000].partition(b"</SEC-HEADER>")
    if not sep:
        raise ValueError("missing header")

    def field(k):
        return once(rb"^[ \t]*" + k + rb"[ \t]*([^\r\n]+)", head)

    accepted = datetime.strptime(field(b"<ACCEPTANCE-DATETIME>"), "%Y%m%d%H%M%S")
    filed = datetime.strptime(field(b"FILED AS OF DATE:"), "%Y%m%d").date()
    period = datetime.strptime(field(b"CONFORMED PERIOD OF REPORT:"), "%Y%m%d").date()
    if period > min(filed, accepted.date()) or max(filed, accepted.date()) >= date(
        2022, 1, 1
    ):
        raise ValueError("invalid dates or sealed period")
    return {
        "cik": field(b"CENTRAL INDEX KEY:").zfill(10),
        "accession": field(b"ACCESSION NUMBER:"),
        "form": field(b"CONFORMED SUBMISSION TYPE:"),
        "accepted": accepted,
        "filed": filed,
        "period": period,
    }


def pieces(data, form, instance):
    """Retain the original header and exact primary / instance SGML sections."""
    header = data[:100000].partition(b"</SEC-HEADER>")
    if not header[1]:
        raise ValueError("missing header close")
    out = [header[0] + header[1]]
    pos = 0
    while (pos := data.find(b"<DOCUMENT>", pos)) >= 0:
        end = data.find(b"</DOCUMENT>", pos)
        if end < 0:
            raise ValueError("truncated document")
        text = data.find(b"<TEXT>", pos, end)
        if text < 0:
            raise ValueError("missing document content")
        meta = data[pos:text]
        filename = once(rb"^<FILENAME>([^\r\n]+)", meta)
        kind = once(rb"^<TYPE>([^\r\n]+)", meta)
        if (
            kind == form and filename.lower().endswith((".htm", ".html"))
        ) or filename == instance:
            out.append(data[pos : end + len(b"</DOCUMENT>")])
        pos = end + len(b"</DOCUMENT>")
    if len(out) != 3:
        raise ValueError("missing or ambiguous document")
    return b"\n".join(out)


def documents(data, form, instance):
    primary = []
    xml = []
    for segment in data.split(b"<DOCUMENT>")[1:]:
        meta, sep, body = segment.partition(b"<TEXT>")
        if not sep:
            continue
        name = once(rb"^<FILENAME>([^\r\n]+)", meta)
        kind = once(rb"^<TYPE>([^\r\n]+)", meta)
        body, end, _ = body.partition(b"</TEXT>")
        if kind == form and end and body.strip():
            primary.append((name, digest(body)))
        if name == instance and end:
            xml.append(body.strip())
    if len(primary) != 1 or len(xml) != 1:
        raise ValueError("missing/ambiguous primary or XBRL")
    text = xml[0]
    for tag in (b"XML", b"XBRL"):
        text = (
            text.removeprefix(b"<" + tag + b">")
            .removesuffix(b"</" + tag + b">")
            .strip()
        )
    return primary[0][0], primary[0][1], text


def consolidated(xml, cik, period):
    """Only USD, no segment/scenario. Calendar-year or 52/53-week durations."""
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise ValueError("unexpected XML declaration")
    root = ET.fromstring(xml)
    if root.tag != XBRL + "xbrl":
        raise ValueError("bad XBRL root")
    usd = set()
    for u in root.findall(XBRL + "unit"):
        if len(u) == 1 and u.findtext(XBRL + "measure") == "iso4217:USD":
            usd.add(u.attrib["id"])
    contexts = {}
    for c in root.findall(XBRL + "context"):
        entity = c.findtext(".//" + XBRL + "identifier")
        if not entity or entity.strip().zfill(10) != cik:
            continue
        if (
            c.find(".//" + XBRL + "segment") is not None
            or c.find(XBRL + "scenario") is not None
        ):
            continue
        p = c.find(XBRL + "period")
        key = c.attrib["id"]
        if p.findtext(XBRL + "instant") == period.isoformat():
            contexts[key] = "stock"
        elif p.findtext(XBRL + "endDate") == period.isoformat():
            start = date.fromisoformat(p.findtext(XBRL + "startDate"))
            if 364 <= (period - start).days + 1 <= 371:
                contexts[key] = "flow"
    values = {k: set() for k in FIELDS.values()}
    for fact in root:
        ns, _, tag = fact.tag.partition("}")
        if tag not in FIELDS or not ns.startswith(
            ("{http://fasb.org/us-gaap/", "{https://fasb.org/us-gaap/")
        ):
            continue
        if fact.get("unitRef") not in usd or not fact.text:
            continue
        if contexts.get(fact.get("contextRef")) != (
            "stock" if tag == "Assets" else "flow"
        ):
            continue
        v = Decimal(fact.text.strip())
        if not v.is_finite():
            raise ValueError("nonfinite fact")
        values[FIELDS[tag]].add(v)
    return {k: next(iter(v)) if len(v) == 1 else None for k, v in values.items()}


def first_session(calendar, filed, accepted):
    """Calendar is an ascending sequence of actual session dates."""
    limit = max(filed, accepted.date())
    return next((d for d in calendar if d > limit), None)


def window(original, amendment):
    if (
        (original["form"], amendment["form"]) != ("10-K", "10-K/A")
        or any(original[k] != amendment[k] for k in ("cik", "period"))
        or original["accepted"] >= amendment["accepted"]
    ):
        raise ValueError("invalid amendment chain")
    start, end = original["first_session"], amendment["first_session"]
    if start is None or end is None or start >= end:
        raise ValueError("no complete interval")
    return start, end


def inspect(data, row, sessions):
    h = read_header(data)
    if h["form"] not in ("10-K", "10-K/A") or any(
        h[k] != getattr(row, k) for k in ("cik", "accession", "form")
    ):
        raise ValueError("filing identity mismatch")
    name, primary_hash, xml = documents(data, h["form"], row.instance)
    facts = consolidated(xml, h["cik"], h["period"])
    h.update(
        primary=name,
        primary_sha256=primary_hash,
        instance_sha256=digest(xml),
        first_session=first_session(sessions, h["filed"], h["accepted"]),
        fsds_session=first_session(sessions, row.filed.date(), row.accepted),
        filed_match=h["filed"] == row.filed.date(),
        period_match=h["period"] == row.period.date(),
        fsds_minus_header_seconds=int((row.accepted - h["accepted"]).total_seconds()),
    )
    for k, value in facts.items():
        other = getattr(row, k)
        if value is None:
            result = "both_absent" if pd.isna(other) else "instance_unresolved"
        elif pd.isna(other):
            result = "fsds_absent"
        else:
            result = "match" if value == Decimal(str(other)) else "different"
        h[k] = str(value) if value is not None else None
        h[k + "_status"] = result
    return h


def archive_url(r):
    return (
        f"https://www.sec.gov/Archives/edgar/data/{int(r.cik)}/"
        f"{r.accession.replace('-', '')}/{r.accession}.txt"
    )


def compact(db, raw, output):
    """Offline reduction from original SEC submissions. Keep excluded exhibits private."""
    import zipfile

    receipts = [
        json.loads(line) for line in (raw / "receipts.jsonl").read_text().splitlines()
    ]
    targets = {
        r["target"]: r
        for r in receipts
        if r["status"] == 200 and r["target"].endswith(".txt")
    }
    manifest = []
    with zipfile.ZipFile(
        output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as out:
        for name, r in sorted(targets.items()):
            if not re.fullmatch(r"\d{10}-\d{2}-\d{6}\.txt", name):
                raise ValueError("invalid accession")
            row = next(
                db.execute("select * from annual where accession=?", [name[:-4]])
                .df()
                .itertuples()
            )
            data = (raw / name).read_bytes()
            if r["url"] != archive_url(row) or digest(data) != r["sha256"]:
                raise ValueError("source receipt mismatch")
            capture = pieces(data, row.form, row.instance)
            out.writestr(name, capture)
            manifest.append(
                dict(**r, extract_sha256=digest(capture), extract_bytes=len(capture))
            )
        out.writestr("manifest.json", json.dumps(manifest, indent=2))


def checked_manifest(body):
    if digest(body) != MANIFEST_SHA256:
        raise ValueError("unrecognized archival capture")
    return json.loads(body)


def replay(db, bundle):
    import zipfile

    days = (
        db.execute("select day from calendar where day < '2022-01-01' order by day")
        .df()
        .day.dt.date.tolist()
    )
    records = []
    with zipfile.ZipFile(bundle) as z:
        for r in checked_manifest(z.read("manifest.json")):
            name = r["target"]
            row = next(
                db.execute("select * from annual where accession=?", [name[:-4]])
                .df()
                .itertuples()
            )
            content = z.read(name)
            if r["url"] != archive_url(row) or digest(content) != r["extract_sha256"]:
                raise ValueError("capture mismatch")
            records.append(inspect(content, row, days))
    df = pd.DataFrame(records).sort_values(["cik", "accepted"])
    if df.accession.duplicated().any():
        raise ValueError("duplicate accession")
    pairs = []
    for _, group in df.groupby(["cik", "period"]):
        if len(group) != 2:
            raise ValueError("incomplete pair or multiple amendments")
        a, b = group.to_dict("records")
        start, end = window(a, b)
        changed = [
            k
            for k in FIELDS.values()
            if a[k] is not None and b[k] is not None and Decimal(a[k]) != Decimal(b[k])
        ]
        i, j = days.index(start), days.index(end)
        pairs.append(
            {
                "cik": a["cik"],
                "period": a["period"],
                "original": a["accession"],
                "amendment": b["accession"],
                "from_inclusive": start,
                "last_permitted": days[j - 1],
                "censor_from_inclusive": end,
                "permitted_sessions": j - i,
                "changed": ",".join(changed),
            }
        )
    counts = df[[k + "_status" for k in FIELDS.values()]].stack().value_counts()
    dist = df.fsds_minus_header_seconds.abs()
    result = {
        "issuers": int(df.cik.nunique()),
        "submissions": len(df),
        "amended_pairs": len(pairs),
        "exact_header_acceptance": int(dist.eq(0).sum()),
        "max_clock_delta_seconds": int(dist.max()),
        "different_filed_date": int((~df.filed_match).sum()),
        "different_period_end": int((~df.period_match).sum()),
        "different_first_session": int(df.first_session.ne(df.fsds_session).sum()),
        "accepted_before_filing_date": int((df.accepted.dt.date < df.filed).sum()),
        "fact_comparisons": {k: int(v) for k, v in sorted(counts.items())},
        "changed_pairs": sum(bool(p["changed"]) for p in pairs),
        "changed_by_tag": {
            k: sum(k in p["changed"].split(",") for p in pairs) for k in FIELDS.values()
        },
    }
    intervals = pd.DataFrame(pairs)
    result["panel_alignment"] = panel_alignment(db, intervals)
    return df, intervals, result


def panel_alignment(db, intervals):
    """Evaluate the existing screen against independently read archive timestamps."""
    from research.panel.features import eligible

    rows = eligible(db).merge(
        intervals, left_on="accession", right_on="original", validate="many_to_one"
    )
    active = rows.stage.eq("eligible")
    early = rows.day.lt(pd.to_datetime(rows.from_inclusive))
    expired = rows.day.ge(pd.to_datetime(rows.censor_from_inclusive))
    if (active & (early | expired)).any():
        raise ValueError("eligible observation outside raw filing window")
    return {
        "candidate_months": len(rows),
        "after_expiry_excluded": int(expired.sum()),
        "eligible_months": int(active.sum()),
        "eligible_outside_window": 0,
    }


def main():
    import duckdb

    database, bundle, out = map(Path, sys.argv[1:4])
    with duckdb.connect(str(database), read_only=True) as db:
        if len(sys.argv) == 5:
            compact(db, Path(sys.argv[4]), bundle)
        df, pairs, result = replay(db, bundle)
    out.mkdir(exist_ok=True)
    df.to_csv(out / "clocks.csv", index=False)
    pairs.to_csv(out / "windows.csv", index=False)
    (out / "filing_clock.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
