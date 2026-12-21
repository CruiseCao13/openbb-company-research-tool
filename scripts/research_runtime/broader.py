"""Route new issuers to a separate cohort while preserving the reviewed release."""

import pandas as pd

from panel import connect
import origins


class Release:
    """Share only immutable baseline inputs with the extension."""
    def __init__(self, root):
        self.root = root

    def __truediv__(self, name):
        if name == "market/bars.parquet":
            return self.root/"extra_prices/bars.parquet"
        if name == "market":
            return self.root/"additional_links"
        if name.startswith("lock"):
            return self.root/("extra_"+name)
        return self.root/name


def combined(root, out):
    links = pd.concat([pd.read_parquet(root/f"marks{i}/links.parquet") for i in range(8)],
                      ignore_index=True)
    if links.duplicated(["manager","quarter_end","cusip"]).any():
        raise ValueError("duplicate manager mark")
    links.sort_values(["manager","quarter_end","cusip"]).to_parquet(out/"links.parquet",index=False)
    for name in ("cover.parquet","sectors.parquet"):
        (out/name).hardlink_to(root/"market"/name)
    return dict(accepted_marks=len(links),managers=links.manager.nunique(),issuers=links.cik.nunique(),
                symbols=links.ticker.nunique(),cusips=links.cusip.nunique())


def new_rows(formed, prior, marks):
    keys = ["manager","ticker","cik","cusip","share_class"]
    # The same three filings must all be active. Never restore a stale previous triple.
    x = formed.merge(prior[["cik","day"]].assign(previous=True),how="left",
                     on=["cik","day"],validate="one_to_one")
    overlap = int(x.previous.notna().sum())
    x = x[x.previous.isna()].drop(columns="previous").reset_index(drop=True)
    history = marks[keys+["quarter_end","reported","original_expires"]].copy()
    dated = x[keys+["day"]].reset_index().merge(history,on=keys)
    dated = dated[dated.reported<dated.day].sort_values("quarter_end").groupby("index").tail(3)
    if not dated.groupby("index").size().eq(3).all() or dated["index"].nunique()!=len(x):
        raise ValueError("missing history after formation")
    invalid = dated[dated.original_expires.notna() & (dated.original_expires<=dated.day)]
    clean = x[~x.index.isin(invalid["index"])]
    return clean, overlap, len(x)-len(clean)


def identify(root, out):
    stats = origins.identify(Release(root),out)
    path = out/"candidates.parquet"
    new, old, amended = new_rows(pd.read_parquet(path),pd.read_parquet(root/"candidates/candidates.parquet"),
                                 pd.read_parquet(root/"additional_links/links.parquet"))
    path.rename(out/"screened.parquet")
    new.to_parquet(path,index=False)
    return dict(screened=stats["eligible"],previous=old,expired=amended,added=len(new),
                issuers=new.cik.nunique(),dates=new.day.nunique())


def prices(root, raw, out):
    with connect() as db:
        db.read_parquet(str(root/"additional_candidates/candidates.parquet")).create_view("cohort")
        db.read_parquet(str(root/"market/bars.parquet")).create_view("prior")
        # Reuse the original records in full for existing tickers. Extend missing symbols only.
        db.execute("""create temp table extra as select distinct ticker from cohort
                       except select distinct ticker from prior""")
        for name in ("prices","dividend_events","split_events"):
            db.read_parquet(str(raw/f"yahoo-finance-data/stock_{name}.parquet")).create_view(name)
        db.read_csv(str(raw/"iex.csv")).create_view("comparison")
        db.execute("""
            create temp table extra_bars as
            with divs as (select symbol,report_date,count(*) n,max(amount)::double cash
                          from dividend_events group by all),
            splits as (select distinct symbol,report_date from split_events),
            chk as (select name as symbol,date as day,close as px,volume as vol
                    from comparison qualify count(*) over(partition by name,date)=1),
            obs as (select p.symbol ticker,p.report_date::date as day,p.open::double as open,
                    p.close::double as close,p.volume::double as volume,
                    case when d.n is null then 0.0 when d.n=1 then d.cash end dividend,
                    s.symbol is not null as factor, chk.px reference_close,chk.vol reference_volume
                    from prices p semi join extra e on p.symbol=e.ticker
                    left join divs d using(symbol,report_date)
                    left join splits s using(symbol,report_date)
                    left join chk on p.symbol=chk.symbol and p.report_date::date=chk.day
                    where p.report_date between '2013-01-01' and '2020-12-31'
                    qualify count(*) over(partition by p.symbol,p.report_date)=1)
            select *,abs(1e4*(close/lag(close) over w-reference_close/lag(reference_close) over w)) diff_bp,
                abs(reference_close-close) close_gap,abs(volume/nullif(reference_volume,0)-1) vol_gap
            from obs window w as (partition by ticker order by day)
        """)
        db.sql("""select * from prior where ticker in (select ticker from cohort)
                  union all by name select * from extra_bars order by ticker, day""").write_parquet(
                      str(out/"bars.parquet"), compression="zstd")
        counts = db.sql("""select count(*) added_bars, count(distinct ticker) new_tickers,
                     count(diff_bp) overlap, count(*) filter(where diff_bp>5) disputes from extra_bars""")
        return dict(**counts.df().to_dict("records")[0],independent_certifications=0)


def form_year(root,out,year):
    return origins.lock_year(Release(root),root/"additional_candidates",out,year)
