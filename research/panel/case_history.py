"""Offline adverse-case audit only. Ticker matches never establish security linkage."""

import json
import numpy as np
from pathlib import Path
import duckdb
import pandas as pd

SOURCES = ("yahoo", "marjanovic", "iex")


def candidates(feed, ticker, dates, other_issue=False):
    sub = feed[feed.ticker == ticker]
    if other_issue:
        return sub.iloc[:0]
    return sub[
        sub.day.isin(dates)
        & ~sub.day.duplicated(keep=False)
        & (sub.close > 0)
        & (sub.volume > 0)
        & np.isfinite(sub.close)
        & np.isfinite(sub.volume)
    ]


def build(database, prices, out):
    out = Path(out)
    out.mkdir(exist_ok=True, parents=True)
    with duckdb.connect(str(database), read_only=True) as db:
        events = db.sql("""select security_id,cik,ticker,event_type,try_cast(event_date as date) as cutoff,
           accession as event_filing,accepted_utc as event_reported
           from issuer_events where event_type in ('chapter11','acquisition','delisting','delisting_date_disputed')
           order by ticker,event_type""").df()
        cal = db.sql("select day from calendar order by day").df().day
        conflicts = set(
            db.sql(
                "select ticker from issuer_events group by ticker having count(distinct security_id)>1"
            )
            .df()
            .ticker
        )
        ann = db.sql("""select cik,period,accepted,available_after,form,accession,instance_hint,net_income,assets
          from annual where eligible_date and not ambiguous and cik in (select cik from issuer_events)
          order by accepted,accession""").df()
        feeds = {
            s: db.execute(
                """select ticker,date as day,close,volume from read_parquet(?)
          where ticker in (select ticker from issuer_events) order by ticker,date""",
                [str(Path(prices) / (s + ".parquet"))],
            ).df()
            for s in SOURCES
        }
    parts = []
    for e in events.to_dict("records"):
        cutoff = e["cutoff"]
        # Unknown dates get one retention row per source, no price or financial evidence.
        dates = cal[cal < cutoff].tail(252)
        if pd.notna(cutoff) and len(dates) != 252:
            raise ValueError("incomplete event calendar")
        prior = ann[
            (ann.cik == e["cik"])
            & (ann.period < cutoff)
            & (ann.accepted < cutoff)
            & (ann.available_after < cutoff)
        ]
        report = (
            {f"prior_{k}": v for k, v in prior.iloc[-1].items()} if len(prior) else {}
        )
        for source, feed in feeds.items():
            valid = candidates(feed, e["ticker"], dates, e["ticker"] in conflicts)
            frame = pd.DataFrame({"day": dates if len(dates) else [pd.NaT]}).merge(
                valid.drop(columns="ticker"), how="left", on="day"
            )
            frame = frame.assign(
                **e,
                **report,
                source=source,
                link_verified=False,
                observed=frame.close.notna(),
                prior_reports=len(prior),
                prior_accessions="|".join(prior.accession),
                eligible_for_inference=False,
            )
            parts.append(frame)
    data = pd.DataFrame([r for part in parts for r in part.to_dict("records")])
    if not (data.loc[data.observed, "day"] < data.loc[data.observed, "cutoff"]).all():
        raise ValueError("event-day leakage")
    data.to_parquet(out / "case_history.parquet", index=False)
    summary = {
        "scope": "targeted SEC events, candidate ticker observations only",
        "events": len(events),
        "dated": int(events.cutoff.notna().sum()),
        "unresolved": int(events.cutoff.isna().sum()),
        "event_rows_with_prior_annual": len(
            data[data.prior_reports > 0].drop_duplicates(["event_filing", "event_type"])
        ),
        "source_coverage": {},
        "verified_security_links": 0,
        "terminal_returns": None,
    }
    for s, f in data[data.day.notna()].groupby("source"):
        summary["source_coverage"][s] = {
            "expected": len(f),
            "candidate_rows": int(f.observed.sum()),
            "gaps": int((~f.observed).sum()),
            "dated_events_with_observations": len(
                f[f.observed].drop_duplicates(["event_filing", "event_type"])
            ),
        }
    summary["dated_events_any_candidate"] = len(
        data[data.observed].drop_duplicates(["event_filing", "event_type"])
    )
    (out / "case_history.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


if __name__ == "__main__":
    import sys

    print(build(*sys.argv[1:]))
