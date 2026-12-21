"""Private releases only. Preserve SEC filing clocks and original accession boundaries."""
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
import json

import duckdb
import exchange_calendars as xc
import pandas as pd

from research.data import drivers
from research.panel.french import replay
from research.panel.manager import normalize

FILES = Path(__file__).with_name("sources.json")
DATES = "between '2010-01-01' and '2021-12-31'"


def connect():
    return duckdb.connect(config={"memory_limit": "1150MB", "threads": 2,
                                  "preserve_insertion_order": False, "max_temp_directory_size": "3GB"})


def filing_archive(raw, out):
    yf = raw / "yahoo-finance-data"
    with connect() as db:
        db.read_parquet(str(yf / "stock_sec_filing.parquet")).create_view("feed")
        db.sql(f"""
            select distinct symbol ticker, cik, accession_number accession, company_name as name,
                form_type as form, try_cast(report_date as date) period,
                cast(filing_date as date) filed, try_cast(acceptance_date_time as timestamptz)
                    at time zone 'America/New_York' as accepted, filing_url
            from feed where filing_date {DATES}
              and form_type in ('10-K','10-K/A','8-K','8-K/A','25','25-NSE','15-12G','15-15D')
            order by cik,filed,accession,ticker
        """).write_parquet(str(out / "filings.parquet"), compression="zstd")
        db.read_parquet(str(out / "filings.parquet")).create_view("filings")
        db.read_parquet(str(raw / "edgar_xbrl_companyfacts/Facts_UsGaap.parquet")).create_view("feed_x")
        tags = sorted(set().union(*(drivers.tags(a) for a in drivers.FIELDS.values())))
        db.register("wanted", pd.DataFrame({"item": tags}))
        # Never pool comparative facts bearing later accessions. Keep multiple values for conflict tests.
        db.execute(f"""
            create temp table annual as
            select regexp_extract(source_folder,'^CIK([0-9]{{10}})_',1) as cik, accn as accession,
              form, filed, item, "start" as first_day, "end" as last_day, val_text
            from feed_x join wanted using(item)
            where form in ('10-K','10-K/A') and fp='FY' and filed {DATES}
              and unit_type=if(item='CommonStockSharesOutstanding','shares','USD')
        """)
        db.sql("select * from annual order by cik, accession, item, first_day,last_day,val_text").write_parquet(
            str(out / "annual.parquet"), compression="zstd")
        return {name: db.sql(f"select count(*),count(distinct cik),count(distinct accession) from {name}").fetchone()
                for name in ("filings", "annual")}


def session_index():
    return xc.get_calendar("XNYS", start="2010-01-01", end="2021-12-31").sessions


def fundamentals(archive, out):
    sessions = list(session_index().date)
    with connect() as db:
        db.read_parquet(str(archive / "filings.parquet")).create_view("f")
        db.read_parquet(str(archive / "annual.parquet")).create_view("a")
        # The mirror can associate one accession with several present-day tickers.
        # No substitution across classes. Count CIKs on the accession before matching.
        cursor = db.execute("""
            with entities as (
                select accession, count(distinct cik) registrants from a group by 1
            ), originals as (
                select distinct cik, accession, filed, period, accepted from f where form='10-K'
            )
            select o.*, e.registrants, item, first_day, last_day, val_text
            from originals o join entities e using(accession)
            join a on a.cik=o.cik and a.accession=o.accession and a.filed=o.filed::varchar
            where a.form='10-K' order by o.cik,o.accession
        """)
        changes = pd.read_parquet(archive / "filings.parquet", filters=[("form","=","10-K/A")])
        revisions = defaultdict(list)
        for r in changes.itertuples():
            revisions[r.cik].append(SimpleNamespace(
                period=r.period if pd.notna(r.period) else None, accepted=r.accepted,
                filed=r.filed, accession=r.accession, eligible_date=pd.notna(r.accepted)))
        rows, drops = [], []
        from itertools import chain, groupby
        iterator = chain.from_iterable(iter(lambda: cursor.fetchmany(10000), []))
        for key, group in groupby(iterator, key=lambda x: x[:6]):
            cik, accession, filed, period, accepted, n = key
            obs = dict(cik=cik, accession=accession, filed=filed, period=period, accepted=accepted,
                       form="10-K", registrants=n, eligible_date=bool(period and accepted and
                       period <= filed and period <= accepted.date()))
            if not obs["eligible_date"] or n != 1:
                drops.append((accession, "invalid_clock_or_coregistrant"))
                continue
            row = SimpleNamespace(**obs)
            facts = [(tag, dict(start=start, end=end, val=value, filed=filed.isoformat(), form="10-K"))
                     for *_, tag, start, end, value in group]
            data, reason = drivers.extract(row, facts)
            if data:
                dates, reason = drivers.window(row, revisions[cik], sessions, data["fiscal_end"])
            if reason:
                drops.append((accession, reason))
                continue
            rows.append({**obs, **data, **dates})
    df = pd.DataFrame(rows)
    for key in ["accepted","filed","period","available_from","censor_from","fiscal_start","fiscal_end"]:
        df[key] = pd.to_datetime(df[key])
    duplicate = df.duplicated(["cik","fiscal_end"], False) | df.duplicated("accession", False)
    drops.extend((a, "duplicate_report") for a in df.accession[duplicate])
    df = df[~duplicate]
    df.to_parquet(out / "drivers.parquet", index=False)
    pd.DataFrame(drops, columns=["accession","reason"]).to_parquet(out / "excluded.parquet", index=False)
    return dict(rows=len(df), issuers=df.cik.nunique(), censored=int(df.censor_from.notna().sum()),
                excluded=len(drops), complete_cash=int(df[["cfo","capex"]].notna().all(axis=1).sum()))
