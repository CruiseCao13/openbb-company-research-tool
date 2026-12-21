"""Audit one private SEC annual panel. US business address is not listing status."""

from pathlib import Path
import sys, json
import pandas as pd


def report(dest):
    df = pd.read_parquet(dest / "annual.parquet")
    original = df[
        df.eligible_date
        & (df.form == "10-K")
        & (df.fp == "FY")
        & (df.nciks == "1")
        & (~df.ambiguous)
        & (df.countryba == "US")
        & ~df.cik.isin(["0000320193", "0000789019", "0001045810"])
    ]
    x = (
        original.sort_values("accepted")
        .drop_duplicates(["cik", "period"], keep="first")
        .copy()
    )
    x["year"] = x.filed.dt.year
    x["loss"] = x.net_income < 0
    x["negative_equity"] = x.equity < 0
    x["fcf_negative"] = x.fcf_proxy < 0
    x["micro_assets"] = (x.assets > 0) & (x.assets < 1e8)
    x["large_assets"] = x.assets >= 1e10
    summary = dict(
        rows=len(df),
        CIKs=df.cik.nunique(),
        invalid_date=int((~df.eligible_date).sum()),
        conflicting_facts=int(df.ambiguous.sum()),
        invalid_shares=int(df.shares_invalid.sum()),
        eligible_first_annual_US_ex3=len(x),
        eligible_issuers=x.cik.nunique(),
        eligible_sic2=x.sic2.nunique(),
        loss_firms=x[x.loss].cik.nunique(),
        negative_equity_firms=x[x.negative_equity].cik.nunique(),
        fcf_rows=int(x.fcf_proxy.count()),
    )
    print(summary)
    (dest / "coverage.json").write_text(json.dumps(summary, indent=2) + "\n")
    x.groupby("year").agg(
        issuers=("cik", "nunique"),
        sic2=("sic2", "nunique"),
        fcf=("fcf_proxy", "count"),
        shares=("shares", "count"),
        income=("net_income", "count"),
        loss_rows=("loss", "sum"),
        negative_equity_rows=("negative_equity", "sum"),
        negative_fcf_rows=("fcf_negative", "sum"),
        assets_below_100m=("micro_assets", "sum"),
        assets_at_least_10bn=("large_assets", "sum"),
    ).to_csv(dest / "coverage.csv")


if __name__ == "__main__":
    report(Path(sys.argv[1]))
