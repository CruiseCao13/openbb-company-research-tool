"""Replay privately with python -m research panel --database ... --output ..."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import duckdb
import pandas as pd
import numpy as np
from .build import checked
from .features import features
from .statistics import estimate
from .decisions import compare
from research.core.evidence import UNIMPLEMENTED_GATES
from .sensitivity import downside
from .risk import study as industry_study
from .universe import OMIT

HERE = Path(__file__).parent


def coverage(db, a, x):
    tables = {
        k: db.table(k).count("*").fetchone()[0]
        for k in (
            "annual",
            "holdings",
            "links",
            "issuer_events",
            "spells",
            "corporate_actions",
            "daily",
            "comparisons",
            "formation",
        )
    }
    events = db.table("issuer_events").df()
    removed = db.sql("select * from index_changes where action='remove'").df()
    ends = x[["security_id", "ticker", "end_date"]].drop_duplicates().dropna().copy()
    ends["date"] = (ends.end_date + pd.Timedelta(days=1)).dt.strftime("%Y-%m-%d")
    matched = ends.merge(removed, on=["ticker", "date"], how="left")

    def describe(u):
        return dict(
            rows=len(u),
            issuers=u.cik.nunique(),
            sic2=u.sic2.nunique(),
            loss_issuers=u[u.net_income < 0].cik.nunique(),
            negative_equity=u[u.equity < 0].cik.nunique(),
            assets_below_1bn=u[u.assets < 1e9].cik.nunique(),
            assets_at_least_10bn=u[u.assets >= 1e10].cik.nunique(),
            available_1m=int(u.r1.count()),
            available_12m=int(u.r12.count()),
        )

    return dict(
        tables=tables,
        non_null_quotes=db.sql("select count(px_close) from daily").fetchone()[0],
        annual_filers=db.sql("select count(distinct cik) from annual").fetchone()[0],
        rows_by_stage=a.stage.value_counts().to_dict(),
        linked=describe(x),
        with_1m=describe(x[x.r1.notna()]),
        with_12m=describe(x[x.r12.notna()]),
        unconfirmed_shares_excluded=int(x.unit_conflict.sum()),
        full_80_days=int((x.seen_days == 80).sum()),
        no_lookback_audit=int((x.seen_days == 0).sum()),
        years={str(y): describe(u) for y, u in x.groupby(x.day.dt.year)},
        industry_issuer_counts=x.groupby("sic2").cik.nunique().to_dict(),
        index_removal_reasons=removed.reason.value_counts().to_dict(),
        linked_spells_later_removed=matched.reason.fillna("unclassified")
        .value_counts()
        .to_dict(),
        event_types=events.event_type.value_counts().to_dict(),
        event_overlap_by_cik={
            key: dict(
                issuer_count=e.cik.nunique(),
                in_linked=e.cik[e.cik.isin(x.cik)].nunique(),
                in_realized_month=e.cik[
                    e.cik.isin(x.loc[x.r1.notna(), "cik"])
                ].nunique(),
            )
            for key, e in events.groupby("event_type")
        },
        verified_terminal_settlements=0,
    )


def validate(db):
    pins = json.loads((HERE / "pins.json").read_text())
    entries = db.table("receipts").df()
    if (
        set(entries.path) != {k for k in pins if k.endswith((".json", ".jsonl"))}
        or entries.path.duplicated().any()
    ):
        raise ValueError("missing or duplicate provenance")
    for row in entries.itertuples():
        if (
            hashlib.sha256(row.body.encode()).hexdigest() != pins[row.path]
            or row.sha256 != pins[row.path]
        ):
            raise ValueError("receipt mismatch")
    if db.sql("select min(day),max(day) from calendar").fetchone()[1].year > 2021:
        raise ValueError("holdout access")
    if db.sql("select count(*) from annual where year(filed)>2021").fetchone()[0]:
        raise ValueError("holdout filing")
    if set(db.table("spells").df().ticker) & OMIT:
        raise ValueError("excluded stock")
    if db.sql(
        "select count(*) from formation where day<=available_after or day<=reported_on"
    ).fetchone()[0]:
        raise ValueError("future disclosure")
    quote_log = json.loads(
        entries.loc[entries.path == "priceslab/audit2/audit.json", "body"].item()
    )
    if (
        db.table("comparisons").count("*").fetchone()[0]
        != quote_log["coverage"]["expected_rows"]
    ):
        raise ValueError("audit sequence missing")
    if quote_log["upstream_independence"] or quote_log["action"] != "NO_ACTION":
        raise ValueError("source gate")
    return quote_log


def run(db, out):
    audit = validate(db)
    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as folder:
        for key in ("ff5", "industry", "profitability", "book_market"):
            v = db.table("ff_" + key).df().set_index("date").sort_index()
            v.to_parquet(Path(folder) / (key + ".parquet"))
        risk = industry_study(Path(folder), out / "industry")
    ff = db.table("ff_ff5").df().set_index("date").sort_index()
    ff.index = ff.index.to_period("M")
    a, x = features(db)
    if (
        x.day.dt.year.max() > 2021
        or x.cik.isin(["0000320193", "0000789019", "0001045810"]).any()
    ):
        raise ValueError("scope breach")
    a[
        ["security_id", "cik", "day", "stage", "holder_ref", "accession", "transition"]
    ].to_parquet(out / "eligibility.parquet", index=False)
    x.to_parquet(out / "issuer_months.parquet", index=False)
    results = dict(
        action="NO_ACTION",
        scope="retrospective only, conditional on available labels",
        execution_allowed=False,
        unimplemented_gates=list(UNIMPLEMENTED_GATES),
        upstream_verified=False,
        permanent_security_master=False,
        verified_execution_costs=False,
        protocol_sha256=hashlib.sha256((HERE / "PROTOCOL.md").read_bytes()).hexdigest(),
        coverage=coverage(db, a, x),
        tests=estimate(x, ff, risk, out),
        diagnostic_choices=compare(x, ff, out),
    )
    results["posthoc_H5"] = downside(x, pd.read_parquet(out / "H5_forecasts.parquet"))
    for name, obj in [("summary", results), ("audit", audit)]:
        (out / (name + ".json")).write_text(
            json.dumps(
                obj,
                indent=2,
                sort_keys=True,
                allow_nan=False,
                default=lambda x: x.item() if isinstance(x, np.generic) else str(x),
            )
            + "\n"
        )
    print("NO_ACTION", results["coverage"]["linked"])
    return results


def replay(args):
    if not args.database.is_file() or args.output.exists():
        raise ValueError("expected a private capture file and a new output directory")
    digest = args.sha256 or (HERE / "release.sha256").read_text().split()[0]
    checked(args.database, digest)
    with duckdb.connect(
        str(args.database),
        read_only=True,
        config={"threads": 2, "enable_external_access": False},
    ) as conn:
        run(conn, args.output)
    return 0
