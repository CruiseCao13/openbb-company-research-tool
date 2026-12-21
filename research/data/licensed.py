"""Offline US-equity intake. One private bundle per provider and version.

Pin manifest.json externally by SHA-256. Required fields are provider, version,
captured_at (ISO with offset), request_id, license_ref, usage=private_research,
basis=raw_usd, upstream_families (identities, quotes, actions, terminals, each
a family name or "unknown"), and files (exact filenames below to lowercase
SHA-256). Do not include credentials. Supply only licensed local research data.

Each SCHEMA key names a .parquet file. Column order is immaterial. Permanent
issue IDs are provider-scoped, never tickers. Each issue has one issuer and
one listing interval. Primary exchange ticker intervals and listing periods
are [start, end), null end open. Dates are US market dates. Volume is shares.
Prices are unadjusted USD. Reported daily total returns are fractions EXCLUDING
terminal proceeds and may be null. actions_complete explicitly covers that day.
One normalized event per issue, ex-date and kind. 'dividend' is cash per
post-split share, 'split' is new shares per old share. Declaration and payment
dates may be missing. Mark unsupported distributions incomplete at the source.

A reported terminal return is the separate incremental fraction relative to the
last eligible mark, not a combined daily return. No terminal row for an exit
means unknown, never zero. No automatic chain-linking, license verification,
point-in-time assertion, provider independence certification or trading gate.
"""

import json
import os
import re
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import exchange_calendars as xc
import numpy as np
import pandas as pd

from ..core.finance import total_wealth
from ..panel.build import checked, table


# V = VARCHAR, D = DATE, F = DOUBLE, I = BIGINT, B = BOOLEAN.
SCHEMA = {
    "issues": ("issue_id issuer_id listed delisted", "VVDD"),
    "symbols": ("issue_id venue ticker valid_from valid_to", "VVVDD"),
    "prices": (
        "issue_id trade_date open high low close volume total_return_ex_terminal actions_complete",
        "VDFFFFIFB",
    ),
    "events": ("issue_id event_id kind ex_date declared_date pay_date amount", "VVVDDDF"),
    "terminals": ("issue_id terminal_id status terminal_date terminal_return", "VVVDF"),
}
TYPES = {"V": "VARCHAR", "D": "DATE", "F": "DOUBLE", "I": "BIGINT", "B": "BOOLEAN"}


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate manifest key")
    return result


def _manifest(source, pin):
    def verify(name, sha):
        path = source / name
        if path.is_symlink() or not path.is_file() or not re.fullmatch("[0-9a-f]{64}", sha):
            raise ValueError("require a local file and pinned SHA-256")
        checked(path, sha)

    verify("manifest.json", pin)
    meta = json.loads((source / "manifest.json").read_text(), object_pairs_hook=_unique)
    families = meta["upstream_families"]
    if (
        meta["usage"] != "private_research"
        or meta["basis"] != "raw_usd"
        or set(families) != {"identities", "quotes", "actions", "terminals"}
        or set(meta["files"]) != {name + ".parquet" for name in SCHEMA}
        or datetime.fromisoformat(meta["captured_at"]).utcoffset() is None
    ):
        raise ValueError("incomplete provenance or wrong usage or basis")
    fields = ("provider", "version", "request_id", "license_ref")
    for value in [*(meta[key] for key in fields), *families.values()]:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("missing provenance")
    for name, sha in meta["files"].items():
        verify(name, sha)
    return meta


def _reject(db, query, reason):
    if db.execute(f"select 1 from ({query}) bad limit 1").fetchone():
        raise ValueError(reason)


def _load(db, source):
    for name, (fields, codes) in SCHEMA.items():
        relation = db.read_parquet(str(source / (name + ".parquet")))
        expected = dict(zip(fields.split(), (TYPES[c] for c in codes), strict=True))
        schema = dict(zip(relation.columns, map(str, relation.types), strict=True))
        if schema != expected:
            raise ValueError("wrong columns or types in " + name)
        relation.create(name)
        for column, dtype in expected.items():
            if dtype == "VARCHAR":
                invalid = f"{column} is null or trim({column})='' or trim({column})!={column}"
            elif dtype in ("DATE", "DOUBLE"):
                invalid = f"not isfinite({column})"
            else:
                continue
            _reject(db, f"select 1 from {name} where {invalid}", f"invalid {name}.{column}")
    for name, key in (
        ("issues", "issue_id"), ("prices", "issue_id,trade_date"),
        ("events", "event_id"), ("events", "issue_id,ex_date,kind"),
        ("terminals", "issue_id"), ("terminals", "terminal_id"),
    ):
        _reject(db, f"select {key} from {name} group by {key} having count(*)>1", "duplicate " + name)
    _reject(db, """
        select 1 from issues where listed is null or delisted<=listed
        union all
        select 1 from issues anti join symbols using(issue_id)
        union all
        select 1 from symbols s left join issues i using(issue_id)
        where i.issue_id is null or s.valid_from is null or s.valid_from<i.listed
           or s.valid_to<=s.valid_from or upper(s.ticker)<>s.ticker or upper(s.venue)<>s.venue
           or (i.delisted is not null and (s.valid_to is null or s.valid_to>i.delisted))
    """, "invalid listing or primary symbol")
    for key in ("issue_id", "venue,ticker"):
        _reject(db, f"""
            select 1 from symbols qualify lead(valid_from) over
                (partition by {key} order by valid_from)<coalesce(valid_to,date 'infinity')
        """, "overlapping primary symbols")
    _reject(db, """
        select 1 from prices p left join symbols s on p.issue_id=s.issue_id
          and p.trade_date>=s.valid_from and (s.valid_to is null or p.trade_date<s.valid_to)
        where s.issue_id is null or p.actions_complete is null or p.total_return_ex_terminal < -1
          or (p.volume>=0 and p.low>0 and p.low<=p.open and p.open<=p.high
              and p.low<=p.close and p.close<=p.high) is not true
    """, "invalid quote or unresolved symbol")
    _reject(db, """
        select 1 from events e left join issues i using(issue_id)
        where i.issue_id is null or e.ex_date is null or e.ex_date<i.listed or e.ex_date>=i.delisted
           or e.kind not in ('dividend','split') or e.amount is null or e.amount<=0
           or (e.kind='split' and e.amount=1) or e.declared_date>e.ex_date
           or e.pay_date<e.declared_date
    """, "invalid corporate action")
    _reject(db, """
        select 1 from terminals t left join issues i using(issue_id)
        where i.delisted is null or t.terminal_date<i.delisted
           or t.status not in ('unknown','reported')
           or (t.status='unknown' and t.terminal_return is not null)
           or (t.status='reported' and (t.terminal_date is null
               or t.terminal_return is null or t.terminal_return < -1))
    """, "invalid terminal record")
    db.execute("""
        create view terminal_status as
        select i.issue_id, i.delisted, t.terminal_id, t.terminal_date, t.terminal_return,
            case when i.delisted is null then 'no_recorded_exit'
                 else coalesce(t.status,'unknown') end as status
        from issues i left join terminals t using(issue_id)
    """)


def _reconstruct(db):
    first, last = db.execute("select min(trade_date),max(trade_date) from prices").fetchone()
    if first is None:
        raise ValueError("no daily prices")
    pad = pd.Timedelta(days=10)
    cal = xc.get_calendar("XNYS", start=pd.Timestamp(first)-pad, end=pd.Timestamp(last)+pad)
    dates = cal.sessions_in_range(pd.Timestamp(first), pd.Timestamp(last)).date
    table(db, "sessions", pd.DataFrame({"trade_date": dates, "ordinal": range(len(dates))}))
    _reject(db, "select 1 from prices anti join sessions using(trade_date)", "non-session price")
    _reject(db, """
        select 1 from events e anti join sessions s on e.ex_date=s.trade_date
        where e.ex_date between (select min(trade_date) from sessions)
                            and (select max(trade_date) from sessions)
    """, "non-session ex-date inside quote window")
    db.execute("""
        create table reconstructed(issue_id varchar, trade_date date, cash_return_ex_terminal double)
    """)
    # Separate read cursor streams bounded batches. A real prior close anchors
    # each run, including a run starting at a batch boundary. No gap filling.
    cursor = db.cursor().execute("""
        with daily as (
            select p.*, ordinal, lag(ordinal) over w as previous_session,
                   lag(p.close) over w as previous_close
            from prices p join sessions using(trade_date)
            window w as (partition by p.issue_id order by trade_date)
        )
        select p.issue_id,p.trade_date,p.ordinal,p.close,p.previous_close,
               coalesce(d.amount,0.0) as dividend,coalesce(s.amount,1.0) as split_ratio
        from daily p left join events d on p.issue_id=d.issue_id
          and p.trade_date=d.ex_date and d.kind='dividend'
        left join events s on p.issue_id=s.issue_id
          and p.trade_date=s.ex_date and s.kind='split'
        where p.actions_complete and p.ordinal=p.previous_session+1
        order by p.issue_id,p.trade_date
    """)
    while True:
        frame = cursor.fetch_df_chunk(64)
        if frame.empty:
            break
        starts = frame.issue_id.ne(frame.issue_id.shift()) | frame.ordinal.diff().ne(1)
        values = []
        for _, part in frame.groupby(starts.cumsum(), sort=False):
            history = pd.DataFrame({
                "close": np.r_[part.previous_close.iloc[0], part.close.to_numpy()],
                "dividend": np.r_[0.0, part.dividend.to_numpy()],
                "split_ratio": np.r_[1.0, part.split_ratio.to_numpy()],
            })
            wealth = total_wealth(history, basis="raw")
            values.append(wealth.pct_change(fill_method=None).iloc[1:].to_numpy())
        result = frame[["issue_id", "trade_date"]].copy()
        result["cash_return_ex_terminal"] = np.concatenate(values)
        if not np.isfinite(result.cash_return_ex_terminal).all():
            raise ValueError("nonfinite derived return")
        db.register("batch", result)
        db.execute("insert into reconstructed select * from batch")
        db.unregister("batch")
    cursor.close()
    db.execute("""
        create view daily as select p.*, s.venue,s.ticker,i.issuer_id,r.cash_return_ex_terminal
        from prices p join issues i using(issue_id) join symbols s
          on p.issue_id=s.issue_id and p.trade_date>=s.valid_from
          and (s.valid_to is null or p.trade_date<s.valid_to)
        left join reconstructed r on r.issue_id=p.issue_id and r.trade_date=p.trade_date
    """)


def ingest(source: Path, destination: Path, *, manifest_sha256: str) -> dict:
    """Build a new private DuckDB. Publish locally only after a complete import."""
    if destination.exists():
        raise FileExistsError(destination)
    source = source.resolve(strict=True)
    if any(ch in str(source) for ch in "*?["):
        raise ValueError("literal input directory required")
    meta = _manifest(source, manifest_sha256)
    with TemporaryDirectory(dir=destination.parent) as scratch:
        path = Path(scratch) / "bundle.duckdb"
        with duckdb.connect(str(path)) as db:
            table(db, "provenance", pd.DataFrame([{
                "manifest_sha256": manifest_sha256, "manifest": json.dumps(meta, sort_keys=True),
                "independence_verified": False, "action": "NO_ACTION",
            }]))
            _load(db, source)
            _reconstruct(db)
            counts = {name: db.execute(f"select count(*) from {name}").fetchone()[0]
                      for name in (*SCHEMA, "reconstructed")}
            counts["unknown_exits"] = db.execute(
                "select count(*) from terminal_status where status='unknown'"
            ).fetchone()[0]
            db.execute("checkpoint")
        os.link(path, destination)
    return {"counts": counts, "action": "NO_ACTION", "independence_verified": False}
