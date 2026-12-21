"""Archive specific EDGAR Companyfacts for historical cash-flow cross-checks."""

import argparse
from pathlib import Path
import json
import duckdb
import pandas as pd
from ..manager import Archive
from ..build import checked
from .. import replay

TAGS = {
    "cash_generated": "NetCashProvidedByUsedInOperatingActivities",
    "cash_spent": "PaymentsToAcquirePropertyPlantAndEquipment",
    "common": "CommonStockSharesOutstanding",
    "cover": "EntityCommonStockSharesOutstanding",
}


def candidates(db, x):
    # Scale of the archived 2020-04 price is checked retrospectively.
    db.register("eligible_months", x)
    return db.sql("""select x.* from eligible_months x join comparisons c
        on x.ticker=c.ticker and x.day=c.date
        where x.market_value_proxy>0 and x.sic2 not like '6%' and x.fcf_proxy>0
        and c.close_usd<=.01 and c.volume_rel<=.001 and c.price_bp<=5
        and c.reinvest_bp<=5 and c.adjusted_bp<=5
        and x.day-x.period<=450*interval '1 day' and x.day-x.mark<=180*interval '1 day'
        and abs(x.close-x.archive_close)<=.01
        and not exists(select * from corporate_actions e where e.kind='factor'
          and e.ticker=x.ticker and e.day between x.period and '2020-04-02')
        qualify row_number() over(partition by x.cik,x.accession order by x.day)=1
        order by x.cik,x.day""").df()


def extract(document, cik):
    if str(document["cik"]).zfill(10) != cik:
        raise ValueError("issuer mismatch")
    data = []
    for field, tag in TAGS.items():
        group = "dei" if field == "cover" else "us-gaap"
        unit = "shares" if field in ("common", "cover") else "USD"
        rows = (
            document["facts"].get(group, {}).get(tag, {}).get("units", {}).get(unit, [])
        )
        for rec in rows:
            if rec["form"] != "10-K" or not "2010-01-01" <= rec["filed"] < "2022-01-01":
                continue
            data.append(
                dict(
                    cik=cik,
                    field=field,
                    tag=tag,
                    unit=unit,
                    accession=rec["accn"],
                    filed=rec["filed"],
                    start=rec.get("start"),
                    end=rec["end"],
                    value=rec["val"],
                )
            )
    return data


def capture(database, months, folder, contact=None):
    checked(database, (replay.HERE / "release.sha256").read_text().split()[0])
    with duckdb.connect(str(database), read_only=True) as db:
        selected = candidates(db, pd.read_parquet(months))
    store = Archive(folder / "documents", contact, not contact)
    data = []
    receipts = []
    for cik in sorted(set(selected.cik)):
        name = f"CIK{cik}.json"
        url = "https://data.sec.gov/api/xbrl/companyfacts/" + name
        log = store.root / (name + ".request.json")
        try:
            raw = store.get(name, url)
            data += extract(json.loads(raw), cik)
        except OSError:
            if not log.exists():
                raise
        meta = json.loads(log.read_text())
        if meta["url"] != url:
            raise ValueError("receipt mismatch")
        receipts.append(dict(cik=cik, **meta))
    facts = pd.DataFrame(data)
    facts.to_parquet(folder / "facts.parquet", index=False)
    (folder / "receipts.json").write_text(json.dumps(receipts, indent=2) + "\n")
    print(
        "candidate originals",
        len(selected),
        "issuers",
        len(receipts),
        "facts",
        len(facts),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ["database", "months", "folder"]:
        p.add_argument(arg, type=Path)
    p.add_argument("--contact")
    capture(**vars(p.parse_args()))
