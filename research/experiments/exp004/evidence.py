"""Offline evidence audit. No external series is used in the trading rule."""

from pathlib import Path
from hashlib import sha256
from datetime import date
import json
import xml.etree.ElementTree as ET
from urllib.request import urlopen
import pandas as pd
import numpy as np
import openpyxl

SOURCE = Path(__file__).with_name("sources.json")
SERIES = {
    "DGS10": "rates",
    "CPIAUCSL": "consumer_prices",
    "GDPC1": "real_output",
    "UNRATE": "employment",
    "BAA10Y": "credit_spread",
    "WALCL": "central_bank_assets",
}
CUSIP = {"MSFT": "594918104", "AAPL": "037833100", "NVDA": "67066G104"}


def verify(folder, fetch=False):
    for key, entry in json.loads(SOURCE.read_text()).items():
        path = folder / key
        if fetch and not path.exists():
            with urlopen(entry["url"], timeout=60) as source:
                raw = source.read()
            if sha256(raw).hexdigest() != entry["sha256"]:
                raise ValueError(
                    f"{key} changed upstream, revalidate as a new snapshot"
                )
            path.write_bytes(raw)
        if sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            raise ValueError("source mismatch " + key)


def vintage(path, code, stamp):
    col = code + "_" + stamp.replace("-", "")
    frame = pd.read_csv(path, index_col=0, na_values=["."])
    if (
        frame.columns.tolist() != [col]
        or not frame.index.is_unique
        or not frame.index.is_monotonic_increasing
    ):
        raise ValueError("wrong vintage or date sequence")
    s = frame[col].dropna()
    if not len(s) or s.index[-1] > stamp or not np.isfinite(s).all():
        raise ValueError("invalid observation")
    return s


def macro(folder, root):
    versions = []
    summary = {}
    for code in SERIES:
        previous = None
        stamps = ["2024-09-30", "2024-12-31"]
        if code == "GDPC1":
            stamps.insert(0, "2024-07-31")
        for stamp in stamps:
            raw = vintage(
                folder
                / (
                    "FREDGDP2024"
                    if stamp == stamps[0] and code == "GDPC1"
                    else code + stamp
                ),
                code,
                stamp,
            )
            common = (
                raw.index.intersection(previous.index) if previous is not None else []
            )
            changed = (
                int((raw.loc[common] != previous.loc[common]).sum())
                if len(common)
                else 0
            )
            df = raw.rename("level").rename_axis("observation").reset_index()
            df["series"] = code
            df["known_by"] = stamp
            df["available_after"] = stamp
            df["earlier_value"] = (
                df.observation.map(previous) if previous is not None else np.nan
            )
            df["changed"] = df.earlier_value.notna() & (df.level != df.earlier_value)
            versions.append(df)
            last = raw.index[-1]
            item = dict(
                observation=last, level=float(raw.iloc[-1]), changes_in_overlap=changed
            )
            if code in ("GDPC1", "CPIAUCSL"):
                item["yoy"] = (
                    raw.iloc[-1]
                    / raw.at[str((pd.Timestamp(last) - pd.DateOffset(years=1)).date())]
                    - 1
                )
            summary.setdefault(code, {})[stamp] = item
            previous = raw
    pd.concat(versions).to_parquet(root / "macro.parquet", index=False)
    return summary


def observable(frame, day):
    date.fromisoformat(day)
    return (
        frame[frame.available_after < day]
        .sort_values("known_by")
        .drop_duplicates(["series", "observation"], keep="last")
    )


def corroborate(folder, frames):
    differences = {}
    for key, day in [("q3", "2024-09-30"), ("13f", "2024-12-31")]:
        values = {v: np.zeros(2) for v in CUSIP.values()}
        for row in ET.parse(folder / key).getroot():
            ident = row.findtext("{*}cusip")
            if (
                ident in values
                and row.find("{*}putCall") is None
                and row.findtext(".//{*}sshPrnamtType") == "SH"
            ):
                values[ident] += [
                    float(row.findtext("{*}value")),
                    float(row.findtext(".//{*}sshPrnamt")),
                ]
        for symbol, idcode in CUSIP.items():
            mv, qty = values[idcode]
            if qty <= 0 or mv <= 0:
                raise ValueError("missing independent mark")
            differences[day + "_" + symbol] = float(
                abs(mv / qty - frames[symbol].at[day, "close"])
            )
    sheet = openpyxl.load_workbook(folder / "ms.xlsx", data_only=True)[
        "Quarterly Dividend"
    ]
    events = [
        (str(d.date()), float(amount))
        for _, amount, _, d, *_ in list(sheet.values)[1:]
        if 2020 <= d.year <= 2024
    ]
    observed = frames["MSFT"].dividend
    quotes = {str(d.date()): v for d, v in observed[observed > 0].items()}
    return dict(
        quarter_end_abs_usd=differences,
        matched_within_cent=sum(v <= 0.01 for v in differences.values()),
        dividend_rows=len(events),
        all_ex_dates_and_amounts_match=len(events) == len(quotes) == 20
        and dict(events) == quotes,
        independent_daily_prices=False,
        complete_actions=False,
    )


if __name__ == "__main__":
    import sys

    dest = Path(sys.argv[1])
    dest.mkdir(exist_ok=True)
    verify(dest, True)
