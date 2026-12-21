"""Post-score filing reconciliation. A notice cannot establish a trading or payment date."""
import json
from pathlib import Path

from panel import connect
from research.panel.checks import digest

MANIFEST = Path(__file__).with_name("filing-index.json")


def files(raw):
    checked = []
    sources = json.loads(MANIFEST.read_text())
    if len(sources)!=16:
        raise ValueError("incomplete index manifest")
    for name, item in sources.items():
        path = raw/"kl3m-index-edgar-filings"/name
        if not path.is_file() or path.stat().st_size!=item["bytes"] or digest(path)!=item["sha256"]:
            raise ValueError("missing or damaged index " + name)
        checked.append(str(path))
    return checked


def extract(raw, out):
    with connect() as db:
        db.read_parquet(files(raw)).create_view("edgar")
        # Avoid joining on current ticker, names or exchange. Preserve duplicate roles.
        db.sql("""
            select distinct lpad(cik,10,'0') cik, accessionNumber accession,
              filingDate::date filed, try_cast(reportDate as date) period,
              form, acceptanceDateTime accepted_text, items,
              list_contains(string_split(replace(items,' ',''),','),'2.02') results_item,
              list_contains(string_split(replace(items,' ',''),','),'3.01') listing_item
            from edgar
            where form in ('10-K','10-K/A','8-K','8-K/A','25','25/A','25-NSE','25-NSE/A',
                           '15-12G','15-15D','15-12B','13F-HR','13F-HR/A')
              and filingDate between '2010-01-01' and '2021-12-31'
              and regexp_full_match(cik,'[0-9]{1,10}')
              and regexp_full_match(accessionNumber,'[0-9]{10}-[0-9]{2}-[0-9]{6}')
            order by form,accession,cik,filed,period,accepted_text,items
        """).write_parquet(str(out/"index.parquet"), compression="zstd")
        db.read_parquet(str(out/"index.parquet")).create_view("idx")
        by_form = db.sql("""select form, count(*) as records, count(distinct accession) accessions,
                         count(distinct cik) entities from idx group by form order by form""").df()
        return dict(by_form=by_form.to_dict("records"), authenticated_settlements=0,
                    independent_market_sources=0)
