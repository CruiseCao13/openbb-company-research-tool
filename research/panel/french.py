"""Download the public Kenneth French portfolio and factor tables for private analysis."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np
import pandas as pd


BASE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
FILES = {
    "industry": "49_Industry_Portfolios",
    "ff5": "F-F_Research_Data_5_Factors_2x3",
    "momentum": "F-F_Momentum_Factor",
    "book_market": "Portfolios_Formed_on_BE-ME",
    "profitability": "Portfolios_Formed_on_OP",
    "cashflow_price": "Portfolios_Formed_on_CF-P",
    "earnings_price": "Portfolios_Formed_on_E-P",
}
FILES.update(
    {
        k + "_daily": v + "_daily"
        for k, v in FILES.items()
        if k in ("industry", "ff5", "momentum")
    }
)
FILES.update(
    {
        k + "_daily": v + "_Daily"
        for k, v in FILES.items()
        if k in ("book_market", "profitability")
    }
)


def utc():
    return datetime.now(timezone.utc).isoformat()


def capture(folder, key):
    url = BASE + FILES[key] + "_CSV.zip"
    path = folder / (key + ".zip")
    meta = folder / (key + ".json")
    if path.exists() or meta.exists():
        raise FileExistsError(key)
    rec = dict(
        source="Kenneth R. French Data Library", url=url, method="GET", start_utc=utc()
    )
    try:
        with urlopen(url, timeout=70) as r:
            raw = r.read()
            rec.update(
                end_utc=utc(),
                status=r.status,
                final_url=r.url,
                last_modified=r.headers.get("Last-Modified"),
                etag=r.headers.get("ETag"),
                server_date=r.headers.get("Date"),
                size_bytes=len(raw),
                sha256=sha256(raw).hexdigest(),
            )
        with ZipFile(BytesIO(raw)) as z:
            (member,) = [n for n in z.namelist() if n.lower().endswith(".csv")]
            content = z.read(member)
            rec.update(
                member=member,
                csv_sha256=sha256(content).hexdigest(),
                version=content.decode("latin1").splitlines()[0].strip(),
            )
        path.write_bytes(raw)
    except Exception as exc:
        rec.update(error=str(exc), end_utc=utc())
        raise
    finally:
        meta.write_text(json.dumps(rec, indent=2) + "\n")
    return rec


def first_returns(data, key):
    """Read only the first VW/factor section. Never use returns after 2021."""
    daily = key.endswith("_daily")
    prefix = key.removesuffix("_daily")
    pattern = re.compile(r"^\d{8}," if daily else r"^\d{6},")
    lines = data.decode("latin1").splitlines()
    begin = next((i for i, row in enumerate(lines) if pattern.match(row)), None)
    if begin is None or begin < 1:
        raise ValueError("missing returns table")
    if prefix not in ("ff5", "momentum"):
        if not re.search(
            r"Value Weight(?:ed)? Returns -- " + ("Daily" if daily else "Monthly"),
            lines[begin - 2],
        ):
            raise ValueError("unrecognized portfolio weighting")
    fields = [s.strip() for s in lines[begin - 1].split(",")]
    if fields[0] or len(fields) != len(set(fields)):
        raise ValueError("bad header")
    fields[0] = "date"
    chosen = []
    for line in lines[begin:]:
        if not pattern.match(line) or line[:4] > "2021":
            break
        if line[:4] >= "2010":
            if len(line.split(",")) != len(fields):
                raise ValueError("incorrect width")
            chosen.append(line)
    frame = pd.read_csv(
        StringIO("\n".join(chosen)), names=fields, index_col=0, dtype=float
    )
    index = pd.to_datetime(
        frame.index.astype("int64").astype(str), format="%Y%m%d" if daily else "%Y%m"
    )
    frame.index = index if daily else index + pd.offsets.MonthEnd(0)
    if (
        frame.empty
        or not frame.index.is_monotonic_increasing
        or not frame.index.is_unique
    ):
        raise ValueError("incomplete or unordered table")
    if prefix == "industry" and len(frame.columns) != 49:
        raise ValueError("industry schema changed")
    if prefix == "ff5" and list(frame.columns) != [
        "Mkt-RF",
        "SMB",
        "HML",
        "RMW",
        "CMA",
        "RF",
    ]:
        raise ValueError("factor schema changed")
    if prefix == "momentum" and list(frame.columns) != ["Mom"]:
        raise ValueError("momentum schema changed")
    if prefix in ("profitability", "book_market", "earnings_price", "cashflow_price"):
        if not {"Lo 20", "Hi 20", "Lo 30", "Hi 30"} <= set(frame.columns):
            raise ValueError("missing sorts")
    if not np.isfinite(frame.to_numpy()).all():
        raise ValueError("nonfinite observations")
    return frame.replace([-99.99, -999], np.nan) / 100


def replay(folder, key):
    rec = json.loads((folder / (key + ".json")).read_text())
    raw = (folder / (key + ".zip")).read_bytes()
    if (
        rec["url"] != BASE + FILES[key] + "_CSV.zip"
        or rec["status"] != 200
        or sha256(raw).hexdigest() != rec["sha256"]
    ):
        raise ValueError("source mismatch " + key)
    with ZipFile(BytesIO(raw)) as z:
        content = z.read(rec["member"])
    if sha256(content).hexdigest() != rec["csv_sha256"]:
        raise ValueError("member digest mismatch")
    return first_returns(content, key)


def build(folder, dest):
    dest.mkdir(exist_ok=False, parents=True)
    summary = {}
    import exchange_calendars as xc

    calendar = xc.get_calendar("XNYS", start="2010-01-01", end="2021-12-31")
    indices = {
        True: calendar.sessions_in_range("2010-01-04", "2021-12-31"),
        False: pd.date_range("2010-01-31", "2021-12-31", freq="ME"),
    }
    for key in FILES:
        frame = replay(folder, key)
        daily = key.endswith("_daily")
        if not frame.index.equals(indices[daily]):
            raise ValueError("calendar mismatch " + key)
        dest_file = dest / (key + ".parquet")
        frame.to_parquet(dest_file)
        summary[key] = dict(
            rows=len(frame),
            columns=len(frame.columns),
            missing=int(frame.isna().sum().sum()),
            first=str(frame.index.min().date()),
            last=str(frame.index.max().date()),
            sha256=sha256(dest_file.read_bytes()).hexdigest(),
        )
    (dest / "validation.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main():
    p = argparse.ArgumentParser()
    p.add_argument("raw", type=Path)
    p.add_argument("tidy", type=Path)
    p.add_argument("--capture", action="store_true")
    args = p.parse_args()
    if args.capture:
        args.raw.mkdir(exist_ok=False, parents=True)
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda k: capture(args.raw, k), FILES))
    print(json.dumps(build(args.raw, args.tidy), indent=2))


if __name__ == "__main__":
    main()
