"""Historical index membership is distinct from listing lifetime."""

import pandas as pd
from pathlib import Path
import sys

OMIT = {"AAPL", "MSFT", "NVDA"}


def membership(path):
    s = pd.read_csv(path, keep_default_na=False, parse_dates=["start_date"])
    end = pd.to_datetime(s.end_date, errors="raise")
    # Removal takes effect on the supplied date. Do not expose future exits.
    s["end_date"] = (end - pd.Timedelta(days=1)).where(end < "2022-01-01")
    s = s[
        (s.start_date < "2022-01-01")
        & (s.end_date.isna() | (s.end_date >= "2010-01-01"))
        & ~s.ticker.isin(OMIT)
    ].copy()
    s["security_id"] = "spell:" + s.ticker + ":" + s.start_date.dt.strftime("%Y%m%d")
    if not s.security_id.is_unique:
        raise ValueError("duplicate membership spell")
    return s


def candidates(s, f):
    # Provisional ticker-as-file-prefix links. Never promote to permanent IDs.
    f = f[
        f.eligible_date
        & ~f.ambiguous
        & f.nciks.eq("1")
        & f.countryinc.eq("US")
        & f.form.eq("10-K")
        & f.fp.eq("FY")
        & f.sic2.notna()
    ].copy()
    ids = s.merge(f, left_on="ticker", right_on="instance_hint")
    ids = ids[
        (ids.end_date.isna() | (ids.available_after < ids.end_date))
        & (ids.period + pd.Timedelta(days=550) >= ids.start_date)
    ].copy()
    ids = ids.sort_values(["security_id", "available_after", "accession"])
    # Reject from the first known collision onwards. No later evidence can alter earlier eligibility.
    first = ids.groupby("security_id").cik.transform("first")
    ids["collision"] = ids.cik.ne(first).groupby(ids.security_id).cummax()
    # A tie cannot become eligible through ASOF ordering.
    ids["collision"] |= ids.duplicated(["security_id", "available_after"], keep=False)
    return ids


if __name__ == "__main__":
    raw, annual, dest = map(Path, sys.argv[1:])
    s = membership(raw / "spans")
    s.to_parquet(dest / "spells.parquet", index=False)
    ids = candidates(s, pd.read_parquet(annual))
    ids.to_parquet(dest / "identities.parquet", index=False)
    print(len(s), len(ids), ids.cik.nunique(), ids.collision.sum())
