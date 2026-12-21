"""Reconcile quarterly statement extracts against original 10-K facts in bounded chunks."""
from pathlib import Path
import json
import re
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

import pandas as pd

from panel import connect
from research.data.drivers import FLOWS
from research.panel.checks import digest
from vintages import PINS

SIZES = dict(zip(("2015q3","2015q4","2016q1","2016q2","2016q3","2016q4","2017q1","2017q2"),
                 (472260321,468983151,570248185,428166190,431137845,429878704,542367751,403939128)))
HOST = "https://www.kaggle.com/api/v1/datasets/download/securities-exchange-commission/financial-statement-extracts/"
ALT = "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"
TAGS = (FLOWS["pretax"][0],FLOWS["tax"][0],FLOWS["cfo"][0],FLOWS["capex"][0],ALT)


def member(z,quarter):
    if z.namelist()!=[quarter+".json"] or z.infolist()[0].file_size!=SIZES[quarter]:
        raise ValueError("unexpected member or uncompressed size")
    return z.namelist()[0]


def acquire(folder,q):
    if q not in SIZES:
        raise ValueError("unknown period")
    target = folder/(q+".json.capture")
    if not target.exists():
        url = HOST+q+".json?datasetVersionNumber=2"
        with tempfile.NamedTemporaryFile(dir=folder) as dst, urlopen(url,timeout=45) as response:
            if response.status!=200:
                raise ValueError("incomplete response")
            while data:=response.read(1024**2):
                if dst.tell()+len(data)>85_000_000:
                    raise ValueError("unexpected archive size")
                dst.write(data)
            dst.flush()
            with ZipFile(dst.name) as z:
                member(z,q)
                if z.testzip() is not None:
                    raise ValueError("failed archive integrity check")
            target.hardlink_to(dst.name)
    signature = digest(target)
    if target.name in PINS and PINS[target.name]!=signature:
        raise ValueError("capture differs")
    return target,signature


def tab(z,name,out,table):
    # Decode an individual JSON string by complete escaped newlines. No large JSON tree.
    marker = b'"'+table.encode()+b'.txt": "'
    tail = b""
    reading = False
    with z.open(name) as source, out.open("w",encoding="utf8") as target:
        while block:=source.read(1024*1024):
            data = tail+block
            if not reading:
                if marker not in data:
                    tail = data[-len(marker):]
                    continue
                reading = True
                data = data.split(marker,1)[1]
            # The last quote must end the string, not a quoted field in a TSV row.
            end = re.search(rb'(?<!\\)"\s*[,}]',data)
            if end:
                section = data[:end.start()]
            else:
                pos = data.rfind(b"\\n")
                if pos<0 or (pos>0 and data[pos-1]==92):
                    raise ValueError("unexpected escaped line")
                section = data[:pos+2]
                tail = data[pos+2:]
            target.write(json.loads(b'"'+section+b'"'))
            if end:
                return
    raise ValueError("table missing or truncated")


def compare(root,raw,out,q):
    archive,signature = acquire(raw/"statement-checks",q)
    with tempfile.TemporaryDirectory(dir=out) as work:
        files = {k:Path(work)/(k+".tsv") for k in ("sub","num")}
        with ZipFile(archive) as z:
            name = member(z,q)
            for k,p in files.items():
                tab(z,name,p,k)
        with connect() as db:
            db.execute("set enable_progress_bar=false")
            for k,p in files.items():
                db.read_csv(str(p),delimiter="\t",quotechar="",header=True,all_varchar=True,
                            strict_mode=True).create_view(k)
            db.read_parquet(str(root/"fundamentals/drivers.parquet")).create_view("drivers")
            db.read_parquet(str(root/"coverage_gap/excluded.parquet")).create_view("gaps")
            db.execute("""
                create temp table originals as
                  select d.cik,d.accession,d.fiscal_end,d.accepted,d.filed,d.pretax,d.tax,d.cfo,d.capex,
                     try_cast(s.accepted as timestamp) as submitted
                  from sub s join drivers d on lpad(s.cik,10,'0')=d.cik and s.adsh=d.accession
                    and s.filed=strftime(d.filed,'%Y%m%d') and s.period=strftime(d.fiscal_end,'%Y%m%d')
                  where s.form='10-K' and s.fp='FY' and s.nciks='1'
                  qualify count(*) over(partition by d.cik,d.accession)=1
            """)
            db.register("tag_map",pd.DataFrame(dict(tag=TAGS,field=["pretax","tax","cfo","capex","other"])))
            db.execute("""
                create temp table reported as
                select o.accession,field,
                    case when count(*)=count(try_cast(n.value as decimal(32,4)))
                    and count(distinct try_cast(n.value as decimal(32,4)))=1
                    then max(try_cast(n.value as decimal(32,4))) end amount
                from num n join originals o on n.adsh=o.accession join tag_map using(tag)
                where n.ddate=strftime(o.fiscal_end,'%Y%m%d') and n.qtrs='4' and n.uom='USD'
                  and n.coreg is null and n.version like 'us-gaap/%'
                group by o.accession,field
            """)
            x = db.sql("""
                with amounts as (
                    select o.*, t.field, t.observed from originals o cross join lateral
                    (values ('pretax',o.pretax),('tax',o.tax),('cfo',o.cfo),('capex',o.capex))
                    t(field,observed)),
                observed as (select * from amounts union all by name
                    select distinct o.*, 'other' as field,g.alternative as observed from originals o
                        join gaps g using(cik,accession) where g.alternative is not null)
                select *,amount=observed as agrees from observed
                left join reported using(accession,field)
                order by accession,field
            """).df()
    if x.empty or x.duplicated(["accession","field"]).any() or x.submitted.isna().any():
        raise ValueError("invalid original statement cohort")
    x.to_parquet(out/"checked.parquet",index=False)
    times = x.drop_duplicates("accession")
    return dict(quarter=q,sha256=signature,originals=len(times),
                minute_matches=int((times.accepted.dt.floor("min")==times.submitted.dt.floor("min")).sum()),
                comparable=int(x.agrees.notna().sum()),equal=int(x.agrees.sum()),
                unequal=int(x.agrees.eq(False).sum()),replacements=0,action="NO_ACTION")


def summarize(root,out):
    import subprocess
    import sys
    inputs = [root/("statements_"+q) for q in SIZES]
    x = pd.concat([pd.read_parquet(p/"checked.parquet") for p in inputs],ignore_index=True)
    receipts = [json.loads((p/"result.json").read_text()) for p in inputs]
    if (x.duplicated(["accession","field"]).any()
            or x.accession.nunique()!=sum(r["originals"] for r in receipts)
            or len(set(r["sha256"] for r in receipts))!=len(inputs)):
        raise ValueError("overlapping or incomplete quarterly releases")
    x[["accession","field","observed","amount"]].to_csv(out/"pairs.csv",index=False)
    binary = Path(sys.executable).with_name("Rscript")
    counts = subprocess.check_output([binary if binary.exists() else "Rscript","--vanilla",
        Path(__file__).with_name("statements.R"),out/"pairs.csv"],text=True,timeout=120)
    totals = {k:sum(r[k] for r in receipts) for k in ("originals","comparable","equal","unequal")}
    if list(map(int,counts.split()))!=list(totals.values()):
        raise ValueError("R reconciliation failed")
    fields = {}
    for field,g in x.groupby("field"):
        fields[field] = dict(pairs=int(g.agrees.notna().sum()),differences=int(g.agrees.eq(False).sum()),
            current_only=int((g.observed.notna() & g.amount.isna()).sum()),
            historical_only=int((g.observed.isna() & g.amount.notna()).sum()))
    times = x.drop_duplicates("accession")
    minute = times.accepted.dt.floor("min")
    close = times.submitted.eq(minute) | times.submitted.eq(minute+pd.Timedelta(minutes=1))
    return dict(**totals,fields=fields,quarters=len(inputs),within_adjacent_minute=int(close.sum()),
                r_check="VERIFIED",source_family="SEC",replacements=0,action="NO_ACTION")
