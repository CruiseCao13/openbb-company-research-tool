"""Materialize the private review layer. No forecast, portfolio or signal."""
import json
import sys
from pathlib import Path

import duckdb
import pandas as pd

from research.core.finance import total_wealth
from research.panel.checks import digest

TABLES = {
    "candidate_quarters": "cohort/quarters.parquet",
    "candidate_sessions": "cohort/daily.parquet",
    "financial_drivers": "drivers/drivers.parquet",
    "disputes": "quality/daily.parquet",
    "disputed_pairs": "quality/pairs.parquet",
    "disputed_by_security": "quality/by_security.parquet",
    "covered_months": "quality/monthly.parquet",
}


def materialize(root: Path, dest: Path, raw_prices: Path):
    """Split-adjusted USD closes paired with reported per-share cash on that basis.

    Keep the vendor-adjusted series separately. Reinvest at the ex-date close.
    No-record sessions count zero *observed* distribution only in this scenario.
    Exclude factors, ambiguous events, gaps and unlinked sessions upstream.
    """
    dest.mkdir(parents=True, exist_ok=False)
    with duckdb.connect(str(dest / "research.duckdb")) as db:
        db.execute("set threads=2; set memory_limit='1300MB'")
        for name, file in TABLES.items():
            db.read_parquet(str(root / file)).create(name)
        db.read_parquet(str(raw_prices)).create_view("quotes_input")
        # No forward fields, retrospective event flags or complete-pair selection.
        # These historical reconstructions still cannot attest a live vintage.
        db.execute("""
            create view formation as
            select origin, candidate_id, cik, cusip, ticker, first_session, sic2,
                accession, period, available_after, filing_13f, disclosure_day,
                manager_shares, annual_replaced, assets, equity, net_income, cfo,
                fcf_proxy, size_band, prior_return, prior_activity, prior_volatility,
                prior_impact
            from candidate_quarters where linked and prior_complete
        """)
        path = db.sql("""
            select d.origin, d.day, d.session_offset, d.event_status,
                p.close::double as close, d.cash::double as reported_cash
            from candidate_sessions d join candidate_quarters q using(origin)
            join quotes_input p on p.symbol=d.ticker and p.report_date=d.day
            where q.return_eligible and d.session_offset between 0 and 21
            order by d.origin,d.day
        """).df()
        db.execute("drop view quotes_input")
        path["dividend"] = path.reported_cash.mask(path.event_status.eq("no_cash_record"), 0.)
        path["split_ratio"] = 1.
        # One initial dollar per origin. The anchor dividend belongs to earlier holders.
        records = []
        for origin, block in path.groupby("origin", sort=False):
            if block.session_offset.tolist() != list(range(22)):
                continue
            w = total_wealth(block.set_index("day"), basis="split_adjusted")
            records.append((int(origin), float(w.iloc[-1] - 1)))
        returns = pd.DataFrame(records, columns=["origin", "reinvested_return"])
        db.register("observed", returns)
        db.execute("""
            create table labels as
            select f.origin, f.candidate_id, f.cik, f.first_session, q.outcome_end,
                q.forward_return as archive_return, r.reinvested_return,
                q.first_outcome_gap, q.dividend_days, q.factor_days
            from formation f join candidate_quarters q using(origin)
            left join observed r using(origin) order by f.origin
        """)
        db.sql("select * from labels order by origin").write_parquet(
            str(dest / "labels.parquet"), compression="zstd"
        )
        coverage = db.sql("""
            select count(*) as origins, count(distinct cik) as issuers,
                count(reinvested_return) as labelled,
                count(distinct cik) filter(where reinvested_return is not null) as labelled_ciks,
                count(*) filter(where reinvested_return is null) as missing,
                count(*) filter(where dividend_days>0 and reinvested_return is not null) as with_cash,
                min(first_session) filter(where reinvested_return is not null) as first_origin,
                max(outcome_end) filter(where reinvested_return is not null) as last_endpoint
            from labels
        """).df().iloc[0].to_dict()
    summary = dict(
        coverage={k: str(v.date()) if hasattr(v, "date") else int(v) for k, v in coverage.items()},
        inputs={file: digest(root / file) for file in TABLES.values()},
        price_sha256=digest(raw_prices), labels_sha256=digest(dest / "labels.parquet"),
        price_basis="defeatbeta Yahoo split-adjusted, cash reinvested at ex-date close",
        limits="One shared upstream, unconfirmed event completeness, no terminal imputation",
        action="NO_ACTION", status="UNVERIFIED",
    )
    (dest / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


if __name__ == "__main__":
    print(materialize(*map(Path, sys.argv[1:]))["coverage"])
