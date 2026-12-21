"""SEC FSDS, as filed. One observation per original or amended annual filing.

Keep SEC acceptance as the reported wall-clock timestamp, with unknown timezone.
Information is not eligible until strictly after both filing and acceptance dates.
CIK identifies registrants, not securities. Never infer a listing from a 10-K.
"""

import csv
import hashlib
import io
import re
import json
from pathlib import Path
import sys
import zipfile
import numpy as np
import pandas as pd

SUB = "adsh cik name sic countryba countryinc form period filed accepted fy fp nciks instance".split()
FLOW = {
    "NetIncomeLoss": "net_income",
    "NetCashProvidedByUsedInOperatingActivities": "cfo",
    "PaymentsToAcquirePropertyPlantAndEquipment": "capex",
}
STOCK = {
    "CommonStockSharesOutstanding": "shares",
    "Assets": "assets",
    "Liabilities": "liabilities",
    "AssetsCurrent": "current_assets",
    "LiabilitiesCurrent": "current_liabilities",
    "CashAndCashEquivalentsAtCarryingValue": "cash",
    "StockholdersEquity": "equity",
}
TAGS = {**FLOW, **STOCK}


def parse(z):
    with z.open("sub.txt") as raw:
        reader = csv.DictReader(
            io.TextIOWrapper(raw, encoding="latin1"),
            delimiter="\t",
            quoting=csv.QUOTE_NONE,
        )
        records = {}
        for row in reader:
            if row["form"] not in ("10-K", "10-K/A"):
                continue
            if row["adsh"] in records:
                raise ValueError("duplicate accession")
            rec = {k: row[k] for k in SUB}
            records[row["adsh"]] = rec
    facts = {}
    fields = {k.encode(): (v, b"4" if k in FLOW else b"0") for k, v in TAGS.items()}
    periods = {k.encode(): v["period"].encode() for k, v in records.items()}
    with z.open("num.txt") as raw:
        if (
            raw.readline().split()
            != b"adsh tag version ddate qtrs uom segments coreg value footnote".split()
        ):
            raise ValueError("unexpected SEC NUM layout")
        for row in raw:
            parts = row.split(b"\t", 2)
            tag = fields.get(parts[1])
            if tag is None or parts[0] not in periods:
                continue
            version, period, span, unit, segments, coreg, val, _ = parts[2].split(
                b"\t", 7
            )
            if (
                segments
                or coreg
                or unit != (b"shares" if tag[0] == "shares" else b"USD")
                or not version.startswith(b"us-gaap/")
                or span != tag[1]
                or period != periods[parts[0]]
                or not val
            ):
                continue
            if not np.isfinite(float(val)):
                raise ValueError("bad fact")
            facts.setdefault((parts[0].decode(), tag[0]), set()).add(float(val))
    for (adsh, k), values in facts.items():
        rec = records[adsh]
        if len(values) == 1:
            rec[k] = next(iter(values))
        else:
            rec["ambiguous"] = True
    df = pd.DataFrame(records.values()).reindex(
        columns=SUB + list(TAGS.values()) + ["ambiguous"]
    )
    df["ambiguous"] = df.ambiguous.eq(True)
    for col in TAGS.values():
        df[col] = pd.to_numeric(df[col]).astype("float64")
    if not df.cik.str.fullmatch("[0-9]{1,10}").all() or df.cik.eq("0").any():
        raise ValueError("bad CIK")
    df["cik"] = df.cik.str.zfill(10)
    for col in ["period", "filed"]:
        df[col] = pd.to_datetime(df[col], format="%Y%m%d", errors="coerce")
    df["accepted"] = pd.to_datetime(df.accepted, errors="coerce", format="mixed")
    df["available_after"] = df.filed.where(
        df.filed >= df.accepted.dt.normalize(), df.accepted.dt.normalize()
    )
    df["eligible_date"] = (
        df.accepted.notna()
        & df.filed.notna()
        & df.period.notna()
        & (df.period <= df.accepted)
    )
    df.loc[~df.eligible_date, "available_after"] = pd.NaT
    df["sic2"] = df.sic.where(df.sic.str.fullmatch("[0-9]{1,4}")).str.zfill(4).str[:2]
    df["fcf_proxy"] = (df.cfo - df.capex).where(df.capex >= 0)
    df["shares_basis"] = "us-gaap:CommonStockSharesOutstanding"
    df["shares_date"] = df.period.where(df.shares.notna())
    return df.rename(columns={"adsh": "accession"})


def check_code(code):
    if not re.fullmatch(r"20[0-9]{2}q[1-4]", code) or int(code[:4]) >= 2022:
        raise ValueError("invalid quarter or reserved holdout")


def extract(archive, meta):
    check_code(meta["quarter"])
    with archive.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != meta["sha256"]:
            raise ValueError("source digest mismatch")
    with zipfile.ZipFile(archive) as z:
        df = parse(z)
    df["source_quarter"] = meta["quarter"]
    return df


def process(root, code):
    check_code(code)
    rec = json.loads((root / f"{code}.json").read_text())
    if rec["quarter"] != code or rec["result"] != "downloaded":
        raise ValueError("failed download")
    result = extract(root / f"{code}.zip", rec)
    print(code, len(result), result.fcf_proxy.notna().sum(), flush=True)
    return result


def asof(df, day):
    early = df[df.eligible_date & (df.available_after < pd.Timestamp(day).normalize())]
    return early.sort_values(["accepted", "accession"]).drop_duplicates(
        ["cik", "period"], keep="last"
    )


def combine(source, parts, destination, codes):
    for code in codes:
        check_code(code)
    if not codes or len(set(codes)) != len(codes):
        raise ValueError("no holdout access")
    manifest = [json.loads((source / f"{c}.json").read_text()) for c in sorted(codes)]
    df = pd.concat(
        [pd.read_parquet(parts / f"{c}.parquet") for c in sorted(codes)],
        ignore_index=True,
    )
    if df.accession.duplicated().any() or not df.cik.str.fullmatch("[0-9]{10}").all():
        raise ValueError("invalid filing IDs")
    df["shares_invalid"] = df.shares.notna() & (df.shares <= 0)
    df.loc[df.shares_invalid, "shares"] = np.nan
    df.loc[df.shares_invalid, "shares_date"] = pd.NaT
    df["eligible_date"] &= (df.accepted < "2022-01-01") & (df.filed < "2022-01-01")
    df.loc[~df.eligible_date, "available_after"] = pd.NaT
    df["instance_hint"] = df.instance.str.extract(
        r"^([A-Za-z]{1,6})[-_][0-9]{8}", expand=False
    ).str.upper()
    destination.mkdir(parents=True, exist_ok=True)
    df.to_parquet(destination / "annual.parquet", index=False)
    (destination / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return df


if __name__ == "__main__":
    source, dest = map(Path, sys.argv[1:3])
    dest.mkdir(parents=True, exist_ok=True)
    for code in sys.argv[3:]:
        process(source, code).to_parquet(dest / f"{code}.parquet", index=False)
    combine(source, dest, dest, sys.argv[3:])
