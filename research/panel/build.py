"""Build one relocatable private database. Capture paths are input only."""

from pathlib import Path
import sys, json, hashlib
import pandas as pd
import duckdb
import exchange_calendars as xc
from .events import load_events, verify_capture
from .universe import membership, candidates
from .manager import link


def checked(path, digest):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError("capture mismatch: " + path.name)


def table(db, name, frame):
    db.register("incoming", frame)
    db.execute("CREATE TABLE " + name + " AS SELECT * FROM incoming")
    db.unregister("incoming")


def build(base, dest):
    if dest.exists():
        raise FileExistsError(dest)
    p = base / "priceslab"
    raw = base / "db/raw"
    sec = base / "seclab/full"
    mgr = base / "managerlab"
    french = base / "frenchlab/tidy"
    audit = p / "audit2"
    load = lambda path: json.loads(path.read_text())
    pins = load(Path(__file__).with_name("pins.json"))
    receipts = []
    for name, digest in pins.items():
        checked(base / name, digest)
        if name.endswith((".json", ".jsonl")):
            receipts.append(
                dict(path=name, sha256=digest, body=(base / name).read_text())
            )
    log = load(audit / "audit.json")
    for name, digest in log["inputs"].items():
        folder = (
            raw if name == "spans" else p if name.startswith("stock_") else p / "parsed"
        )
        checked(folder / name, digest)
    checked(
        raw / "spdelta",
        "901f3526eb113317084859b13226ff2350d1f8b995e4dca20759821a386d13ad",
    )
    verify_capture(base / "eventlab")
    annual = pd.read_parquet(sec / "annual.parquet")
    if annual.accession.duplicated().any() or (annual.filed.dt.year > 2021).any():
        raise ValueError("SEC boundary")
    spells = membership(raw / "spans")
    ids = candidates(spells, annual)
    events = pd.DataFrame(load_events())
    delta = pd.read_csv(raw / "spdelta", keep_default_na=False)
    delta = delta[delta.date.between("2010-01-01", "2021-12-31")]
    holdings = pd.read_parquet(mgr / "holdings.parquet")
    links = link(holdings, ids, p / "parsed/yahoo.parquet")
    sessions = xc.get_calendar(
        "XNYS", start="2009-12-01", end="2022-01-31"
    ).sessions_in_range("2010-01-01", "2021-12-31")
    with duckdb.connect(
        str(dest), config={"threads": 3, "memory_limit": "2300MB"}
    ) as db:
        for name, frame in dict(
            receipts=pd.DataFrame(receipts),
            spells=spells,
            annual=annual,
            identities=ids,
            issuer_events=events,
            index_changes=delta,
            holdings=holdings,
            links=links,
            calendar=pd.DataFrame({"day": sessions.date}),
        ).items():
            table(db, name, frame)
        for path in sorted(base / n for n in pins if n.startswith("frenchlab/tidy/")):
            frame = pd.read_parquet(path)
            if frame.index.max().year > 2021:
                raise ValueError("factor boundary")
            table(db, "ff_" + path.stem, frame.reset_index())
        db.read_parquet(str(audit / "daily.parquet")).create_view("audit_input")
        db.execute("create table comparisons as select * from audit_input")
        for key in ("prices", "dividend_events", "split_events"):
            db.read_parquet(str(p / f"stock_{key}.parquet")).create_view("src_" + key)
        db.read_parquet(str(p / "parsed/yahoo.parquet")).create_view("legacy")
        db.execute("""create table corporate_actions as
        select symbol ticker,report_date::date as day,'cash' kind, amount::double amount,NULL::varchar ratio
        from src_dividend_events where report_date between '2010-01-01' and '2021-12-31' and symbol in (select ticker from spells)
        union all select symbol,report_date::date,'factor',NULL,split_factor
        from src_split_events where report_date between '2010-01-01' and '2021-12-31' and symbol in (select ticker from spells)""")
        db.execute("""create table daily as
          with observed as (
           select symbol ticker,report_date::date as day,open::double as px_open,close::double as px_close,
           high::double as high,low::double as low,volume from src_prices
           where report_date between '2010-01-01' and '2021-12-31' and symbol in (select ticker from spells)
          ), dividends as (
           select ticker,day,sum(amount) as dividend,count(*) as events from corporate_actions where kind='cash' group by all
          )
          select s.security_id,s.ticker,c.day,o.* exclude(ticker,day),d.dividend,d.events,
            l.close as archive_close,l.adj_close as archive_adjusted
          from spells s join calendar c on c.day>=s.start_date and (s.end_date is null or c.day<=s.end_date)
          left join observed o on o.ticker=s.ticker and o.day=c.day
          left join dividends d on d.ticker=s.ticker and d.day=c.day
          left join legacy l on l.ticker=s.ticker and l.date=c.day order by s.security_id,c.day""")
        if db.sql("select count(*)-count(distinct (ticker,day)) from daily").fetchone()[
            0
        ]:
            raise ValueError("duplicate date, quote or spell")
        db.execute("""create table origin as with ends as (select max(day) as day from calendar group by year(day),month(day))
        select d.security_id,d.ticker,d.day,i.* exclude(security_id,ticker)
        from daily d join ends e on d.day=e.day
        asof left join (select * from identities qualify row_number() over (partition by security_id,available_after order by accession)=1) i on i.security_id=d.security_id and d.day>i.available_after""")
        db.execute("""create table reported as
           select security_id, cast(timezone('America/New_York',accepted) as date) reported_on,
             valid_until,quarter_end,cusip,share_delta_pct,accession as manager_filing
           from links""")
        db.execute("""create table formation as select x.*,r.reported_on, r.quarter_end,
                  r.manager_filing,r.cusip,
                  case when x.day-r.quarter_end::date<=180 and r.manager_filing=g.latest
                    and (r.valid_until is null or x.day<timezone('America/New_York',r.valid_until)::date)
                    then r.share_delta_pct end as manager_delta
            from origin x asof left join
          (select distinct timezone('America/New_York',accepted)::date as disclosed,accession as latest from holdings) g
           on x.day>g.disclosed
           asof left join reported r on x.security_id=r.security_id and x.day>r.reported_on""")
        db.execute("drop table origin")
        db.execute("drop table reported")
        db.execute("checkpoint")


if __name__ == "__main__":
    build(*map(Path, sys.argv[1:3]))
