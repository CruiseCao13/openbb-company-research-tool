"""Secondary disclosure diagnostic. No path from realized misses into formation."""
from collections import Counter
import json
from pathlib import Path

import numpy as np
import pandas as pd

from event_details import PIN
from inputs import check, worker
from panel import session_index, connect
from primary import DETAILS, first_session, validate_detail


def evidence(inputs):
    raw = inputs.data / "raw"
    docs = {}
    for name, pin in (("filing-details/inspected.json", DETAILS),
                      ("statement-checks/items.json", PIN)):
        path = raw / name
        check(path.is_file(), "Missing raw/" + name)
        check(worker.digest(path) == pin, "Changed timing evidence: " + name)
        inputs.hashes[name] = pin
        rows = json.loads(path.read_text())
        for row in rows.get("records", []) if isinstance(rows, dict) else rows:
            if row["form"] != "8-K":
                continue
            key = (*validate_detail(row), pd.Timestamp(row["filed"]))
            value = (pd.Timestamp(row["accepted"]).normalize(), row["items"])
            check(key not in docs or docs[key] == value, "Conflicting primary timestamps")
            docs[key] = value
    return docs


def cutoff(calendar, filed, text):
    """Retain only dates with the same usable session under both clock readings."""
    if pd.isna(text) or not text:
        return None
    try:
        ts = pd.Timestamp(text)
        if ts.tzinfo is None:
            return None
        utc, eastern = (ts.tz_convert(z).tz_localize(None).normalize()
                        for z in ("UTC", "America/New_York"))
        if first_session(calendar, filed, utc) != first_session(calendar, filed, eastern):
            return None
        return max(filed, utc)
    except (ValueError, IndexError):
        return None


def classify(calendar, anchor, cutoffs, unresolved):
    if unresolved:
        return "unknown"
    if not cutoffs:
        return "none"
    date = min(cutoffs)
    available = first_session(calendar, date, date)
    return "earlier" if available < anchor else "same" if available == anchor else "later"


def bounds(data):
    x = data.assign(hit=data.kind.isin(["earlier", "same"]), unknown=data.kind.eq("unknown"))
    c = x[x.breach].set_index("pair")[["hit", "unknown"]].astype(float)
    ref = x[~x.breach].groupby("pair")[["hit", "unknown"]].mean()
    check(len(c) and c.index.is_unique and set(c.index) == set(ref.index), "Broken matched sets")
    diff = c.hit - ref.hit
    return [(diff - ref.unknown).mean(), (diff + c.unknown).mean()]


def joined(inputs, slots):
    with connect() as db:
        db.register("slots", slots)
        for name, folder, file in (("master", "master", "master"),
                                   ("detail", "filing_index", "index"),
                                   ("review", "primary_clocks", "items")):
            db.read_parquet(str(inputs.checkpoint(folder) / (file + ".parquet"))).create_view(name)
        return db.sql("""
          with hits as (
            select distinct s.slot, s.cik, m.accession, m.filed from slots s
            join master m on s.cik=m.cik and m.form='8-K'
              and abs(date_diff('day', s.anchor, m.filed))<=1
          ), confirmed as (select distinct cik,accession,filed from review where item_confirmed)
          select h.*, c.accession is not null as confirmed,
            case when count(d.accession)=1 then max(d.accepted_text) end as accepted,
            case when count(d.accession)=1 and count(nullif(trim(d.items),''))=1
                 then bool_or(d.results_item) end as has_item
          from hits h left join detail d on d.cik=h.cik and d.accession=h.accession
                 and d.filed=h.filed and d.form='8-K'
          left join confirmed c on c.cik=h.cik and c.accession=h.accession and c.filed=h.filed
          group by all order by h.slot
        """).df()


def split(inputs):
    calendar = session_index()
    x = pd.read_parquet(inputs.checkpoint("event_details") / "reviewed.parquet")
    x = x.loc[x.matched].reset_index(drop=True)
    indexes = calendar.get_indexer(x.anchor)
    check((indexes >= 6).all(), "Anchor outside exchange calendar")
    slots = pd.concat([x.assign(window="actual"), x.assign(window="placebo", anchor=calendar[indexes-5])],
                      ignore_index=True).rename_axis("slot").reset_index()
    linked, docs = joined(inputs, slots), evidence(inputs)
    links = dict(tuple(linked.groupby("slot")))
    rows, provenance = [], Counter()
    for slot in slots.itertuples():
        dates, unresolved = [], False
        group = links.get(slot.slot, linked.iloc[:0])
        if slot.window == "actual":
            check(len(group) == slot.nearby, "Changed original filing window")
        for row in group.itertuples():
            key = (row.cik, row.accession, row.filed)
            item = True if row.confirmed else row.has_item
            if key in docs:
                accepted, items = docs[key]
                if items:
                    check(not row.confirmed or "2.02" in items, "Conflicting reviewed item")
                    item = "2.02" in items
                d = max(accepted, row.filed)
                source = "primary_clock"
            else:
                d = cutoff(calendar, row.filed, row.accepted)
                source = "provisional_clock"
            if pd.isna(item) or (item and d is None):
                unresolved = True
            elif item:
                dates.append(d)
                provenance[(slot.window, source)] += 1
        kind = classify(calendar, slot.anchor, dates, unresolved)
        prev = calendar[calendar.get_loc(slot.anchor)-1]
        rows.append(dict(window=slot.window, pair=slot.pair, breach=bool(slot.breach),
                         anchor=slot.anchor.date(), previous=prev.date(), unresolved=int(unresolved),
                         cutoff=min(dates).date() if dates else None, kind=kind))
    data = pd.DataFrame(rows)
    result = {}
    for name, group in data.groupby("window"):
        result[name] = dict(cases=dict(Counter(group.loc[group.breach, "kind"])),
                            controls=dict(Counter(group.loc[~group.breach, "kind"])),
                            bounds=bounds(group), primary_links=provenance[name, "primary_clock"],
                            provisional_links=provenance[name, "provisional_clock"])
    a, b = result["actual"]["bounds"], result["placebo"]["bounds"]
    result.update(original_nearby_results=int((x.breach & x.label.eq("results_item")).sum()),
                  difference_bounds=[a[0]-b[1], a[1]-b[0]], pairs=x.pair.nunique(),
                  control_slots=int((~x.breach).sum()), causal_claim=False,
                  protocol="bb93bd4130e6194b6c1a7c49c4b92730e921baff")
    return data, result


def run(inputs, verify):
    data, result = split(inputs)
    if verify:
        from archive import independent_r
        answer = independent_r(data, Path(__file__).with_name("timing.R"))
        values = [float(x) for x in answer.split()]
        target = result["actual"]["bounds"] + result["placebo"]["bounds"]
        check(len(values) == 4 and np.allclose(values, target, atol=1e-11, rtol=0),
              "R disagrees on the disclosure contrast")
        result["r_check"] = "VERIFIED"
    return result
