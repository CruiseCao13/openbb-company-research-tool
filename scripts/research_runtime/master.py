"""Reconcile EDGAR indexes by issuer and accession, retaining distinct roles."""
import json
from pathlib import Path

from panel import connect
from research.panel.checks import digest


def extract(raw, out):
    manifest = json.loads(Path(__file__).with_name("master.json").read_text())
    files = []
    if len(manifest)!=20:
        raise ValueError("incomplete master index manifest")
    for name, meta in manifest.items():
        path = raw / "SEC_filings_1994_2024" / name
        if not path.is_file() or path.stat().st_size!=meta["bytes"] or digest(path)!=meta["sha256"]:
            raise ValueError("missing or damaged master index shard")
        files.append(str(path))
    with connect() as db:
        db.read_parquet(files).create_view("feed")
        db.sql("""
            select distinct lpad(cik,10,'0') cik, form_type as form, date_filed::date as filed,
                regexp_extract(filename,'([0-9]{10}-[0-9]{2}-[0-9]{6})[.]txt$',1) accession
            from feed where date_filed between '2010-01-01' and '2021-12-31' and idx_type='master'
            and regexp_full_match(cik,'[0-9]{1,10}')
            and form_type in ('10-K','10-K/A','25','25-NSE','25/A','25-NSE/A','13F-HR',
                              '13F-HR/A','8-K','8-K/A','15-12B','15-12G','15-15D')
            order by form,accession,cik,filed
        """).write_parquet(str(out/"master.parquet"),compression="zstd")
        db.read_parquet(str(out/"master.parquet")).create_view("m")
        if db.sql("select * from m where accession='' limit 1").fetchone():
            raise ValueError("unrecognized accession filename")
        forms = db.sql("""select form,count(*) records,count(distinct accession) accessions,
            count(distinct date_trunc('quarter',filed)) as quarter_count from m group by form order by form""").df()
        return dict(forms=forms.to_dict("records"),authenticated_prices=0,authenticated_settlements=0)
