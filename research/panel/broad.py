"""One-manager, non-index historical candidate extension. Never an investable universe."""

import json
from pathlib import Path
import sys
import duckdb
import numpy as np
import pandas as pd
from .manager import normalize
from .universe import OMIT

BANDS = ["below_300m", "300m_to_2b", "2b_to_10b", "at_least_10b", "unknown"]


def known_issuers(annual, price_date, available):
    # Select the latest prior annual report before testing quality. A later
    # correction, ambiguity or collision may not resurrect an older report.
    known = annual[annual.eligible_date & (annual.available_after < available)]
    originals = known[known.form.eq("10-K") & known.fp.eq("FY")]
    prior = originals[originals.available_after < price_date]
    latest = prior.sort_values(["available_after", "accession"]).drop_duplicates(
        "cik", keep="last"
    )
    revised = known[known.form.eq("10-K/A")][["cik", "period"]].drop_duplicates()
    latest = latest.merge(
        revised.assign(revised=True), how="left", on=["cik", "period"]
    )
    collisions = originals.groupby("instance_hint").cik.nunique()
    valid = (
        latest.countryinc.eq("US")
        & latest.nciks.eq("1")
        & ~latest.ambiguous
        & latest.revised.isna()
        & latest.instance_hint.notna()
        & latest.sic2.notna()
        & latest.instance_hint.map(collisions).eq(1)
        & ~latest.duplicated("key", keep=False)
        & (latest.key != "")
        & (available - latest.period).dt.days.between(0, 550)
    )
    return (
        latest[valid]
        .drop(columns="revised")
        .rename(columns={"instance_hint": "ticker"})
    )


def active_at(spells, day):
    rows = spells.loc[
        spells.start_date.le(day) & (spells.end_date.ge(day) | spells.end_date.isna())
    ]
    return set(rows.ticker)


def classify(frame):
    x = frame.copy()
    # No Yahoo price enters the size proxy or eligibility. The archive can
    # embed post-date splits and vendor survival coverage.
    x["mark_usd"] = x.value_usd / x.manager_shares
    # Diagnostic quarantine after observing SEC unit anomalies. No unit guessing.
    raw = x.mark_usd * x.shares
    x["size_status"] = np.select(
        [
            x.shares.isna() | x.shares_invalid | x.shares_date.ne(x.period),
            x.manager_shares.gt(x.shares),
            x.value_usd.lt(10000),
            ~x.shares.between(100000, 1e10),
            ~x.assets.gt(0),
            ~(raw / x.assets).between(0.01, 100),
        ],
        [
            "shares_unavailable",
            "manager_exceeds_total",
            "coarse_mark",
            "shares_scale",
            "assets_unavailable",
            "capital_to_assets_scale",
        ],
        default="screened_proxy",
    )
    x["cap_proxy"] = raw.where(x.size_status.eq("screened_proxy"))
    x["size_band"] = (
        pd.cut(x.cap_proxy, [0, 3e8, 2e9, 1e10, np.inf], labels=BANDS[:-1], right=False)
        .astype("object")
        .fillna("unknown")
    )
    x["book_to_cap_proxy"] = x.equity / x.cap_proxy
    x["fcf_to_cap_proxy"] = x.fcf_proxy / x.cap_proxy
    x["mark_error_usd"] = (x.close - x.mark_usd).abs()
    x["price_audit"] = np.select(
        [x.close.isna(), x.mark_error_usd.le(0.02)],
        ["missing", "within_2c"],
        default="outside_2c",
    )
    return x


def stats(frame):
    out = {
        "rows": len(frame),
        "issuer_ciks": int(frame.cik.nunique()),
        "sic2_groups": int(frame.sic2.nunique()),
    }
    for c in ("net_income", "cfo", "equity", "fcf_proxy"):
        out[c] = {
            "observed_rows": int(frame[c].notna().sum()),
            "negative_rows": int(frame[c].lt(0).sum()),
            "negative_ciks": int(frame.loc[frame[c].lt(0), "cik"].nunique()),
        }
    return out


def build(db, quotes):
    annual = db.sql("SELECT * FROM annual WHERE available_after < '2020-03-01'").df()
    annual["key"] = annual.name.fillna("").map(normalize)
    holdings = db.sql("""SELECT quarter_end, issuer, cusip, share_class, shares AS manager_shares,
        value_usd, accession AS filing_13f, accepted AS accepted_13f,
        timezone('America/New_York',accepted)::date AS seen,
        timezone('America/New_York',original_expires)::date AS expiry
        FROM holdings WHERE quarter_end BETWEEN '2014-03-31' AND '2019-12-31'""").df()
    holdings["key"] = holdings.issuer.map(normalize)
    spells = db.sql("SELECT ticker,start_date,end_date FROM spells").df()
    members = db.sql(
        "SELECT cik,start_date,end_date,available_after FROM identities"
    ).df()
    sessions = pd.DatetimeIndex(
        db.sql("SELECT day FROM calendar ORDER BY day").df().day
    )
    q = db.sql(
        """WITH days AS (SELECT max(day) AS d FROM calendar
        WHERE year(day) BETWEEN 2014 AND 2019 GROUP BY date_trunc('quarter',day))
        SELECT ticker,date AS price_date,close FROM read_parquet(?) JOIN days ON date=d
        WHERE close>0 and isfinite(close)""",
        params=[str(quotes)],
    ).df()
    if q.duplicated(["price_date", "ticker"]).any():
        raise ValueError("ambiguous quotes")
    quarterly = []
    logs = []
    omitted_cik = {"0000320193", "0000789019", "0001045810"}
    for day, h in holdings.groupby("quarter_end"):
        if h.filing_13f.nunique() != 1:
            raise ValueError("multiple original filings")
        price_date = sessions[sessions <= day][-1]
        available = sessions[sessions > h.seen.iloc[0]][0]
        log = dict(
            quarter_end=str(day.date()),
            first_session=str(available.date()),
            initial=len(h),
        )
        log["original_active"] = int((h.expiry.isna() | h.expiry.gt(available)).sum())
        h = h[h.expiry.isna() | h.expiry.gt(available)]
        h = h[
            (h.key != "")
            & ~h.duplicated("key", False)
            & ~h.duplicated("cusip", False)
            & h.share_class.str.fullmatch(r"COM|COM NEW|COM PAR .*|COM NO PAR")
        ]
        log["unique_ordinary"] = len(h)
        known = known_issuers(annual, price_date, available)
        h = h.merge(known, on="key", validate="one_to_one")
        h = h[~h.ticker.isin(OMIT) & ~h.cik.isin(omitted_cik)]
        log["annual_match"] = len(h)
        inside = active_at(spells, price_date) | active_at(spells, available)
        blocked = members[
            (members.available_after < available)
            & (members.start_date <= available)
            & (members.end_date.isna() | (members.end_date >= price_date))
        ]
        h = (
            h[~h.ticker.isin(inside) & ~h.cik.isin(blocked.cik)]
            .drop(columns="expiry")
            .copy()
        )
        log["outside_spells"] = len(h)
        h["price_date"] = price_date
        h["first_session"] = available
        h["candidate_id"] = h.cik + ":" + h.cusip
        h = h.merge(q, on=["price_date", "ticker"], how="left", validate="one_to_one")
        log["quote_available"] = int(h.close.notna().sum())
        quarterly.append(h)
        logs.append(log)
    result = classify(pd.concat(quarterly, ignore_index=True)).sort_values(
        ["quarter_end", "candidate_id"]
    )
    if result.duplicated(["quarter_end", "cik"]).any():
        raise ValueError("duplicate CIK at quarter")
    summary = dict(
        scope="Vanguard 13F, US SEC filer candidates outside reconstructed S&P membership; not a tradable universe",
        filters={
            k: sum(q[k] for q in logs)
            for k in (
                "initial",
                "original_active",
                "unique_ordinary",
                "annual_match",
                "outside_spells",
                "quote_available",
            )
        },
        proxy_flags={
            str(k): int(n) for k, n in result.size_status.value_counts().items()
        },
        quarterly=logs,
        all=stats(result),
        by_size={k: stats(result[result.size_band.eq(k)]) for k in BANDS},
        quote_audit={
            k: stats(result[result.price_audit.eq(k)])
            for k in ("within_2c", "outside_2c", "missing")
        },
    )
    return result, summary


if __name__ == "__main__":
    source, quotes, out = map(Path, sys.argv[1:])
    with duckdb.connect(str(source), read_only=True) as db:
        rows, summary = build(db, quotes)
    out.mkdir(exist_ok=True, parents=True)
    rows.to_parquet(out / "broad.parquet", index=False)
    (out / "broad.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n"
    )
    print(summary["all"])
