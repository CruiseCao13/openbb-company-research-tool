"""Build provisional research labels from a frozen non-index candidate archive.

python -m research.data.cohort ROOT NEW_DIRECTORY
python -m research.data.cohort align DATABASE DATA_RELEASE ESTIMATES NEW_DIRECTORY
All security-level records are private. Only summary.json is aggregate.
No prediction, simulation, or independent daily quote verification.
"""

import json
from pathlib import Path
import sys

import duckdb
import numpy as np
import pandas as pd

from research.panel.checks import digest
from research.panel.manager import normalize
from research.panel.reconciliation import quote


def origins(db, path):
    """Keep every candidate. Original disclosures cannot revive after expiry."""
    x = pd.read_parquet(path).reset_index(drop=True)
    x["origin"] = np.arange(len(x))
    x["candidate"] = True
    db.register("frozen", x)
    # Exact accession, CUSIP and class. Dated conflicts are not backdated.
    evidence = db.sql("""
        with manager as (
          select accession, cusip, share_class, quarter_end, issuer, shares, value_usd,
            timezone('America/New_York',accepted)::date as disclosure_day,
            timezone('America/New_York',original_expires)::date as manager_expires,
            count(*) over(partition by accession,cusip) as n
          from holdings
        ), annual_changes as (
          select b.origin,
            min(a.available_after) filter(where a.form='10-K/A'
              and a.cik=b.cik and a.period=b.period) amended_after,
            min(a.available_after) filter(where a.form='10-K'
              and a.cik=b.cik and a.accession!=b.accession
              and a.available_after>=b.available_after and a.fp='FY') newer_after,
            min(a.available_after) filter(where a.form='10-K'
              and a.cik=b.cik and a.available_after>=b.available_after
              and a.instance_hint is distinct from b.ticker) changed_after
          from frozen b join annual a on a.cik=b.cik and a.eligible_date
          group by b.origin
        ), ticker_conflicts as (
          select b.origin,min(a.available_after) as conflict_after
          from frozen b join annual a on b.ticker=a.instance_hint and b.cik!=a.cik
          where a.eligible_date and a.form='10-K' group by b.origin
        ), cusip_conflicts as (
          select b.origin,min(a.first_session) as other_cik_from
          from frozen b join frozen a on b.cusip=a.cusip and b.cik!=a.cik group by b.origin
        ), adverse as (
          select b.origin, min(try_cast(e.event_date as date)) as adverse_effective,
            min(greatest(try_cast(e.event_date as date),
              timezone('America/New_York',cast(e.accepted_utc as timestamptz))::date + 1)) as adverse_known,
            bool_or(e.event_type='chapter11') as ever_chapter11,
            bool_or(e.event_type in ('delisting','delisting_date_disputed','equity_cancelled')) as ever_exit
          from frozen b join issuer_events e on b.ticker=e.ticker and b.cik=e.cik
          where e.event_type!='listing' group by b.origin
        )
        select b.origin, m.disclosure_day,m.manager_expires,m.n as manager_rows,
          a.amended_after,a.newer_after,a.changed_after,t.conflict_after,u.other_cik_from,
          e.adverse_effective,e.adverse_known,
          coalesce(e.ever_chapter11,false) as ever_chapter11,
          coalesce(e.ever_exit,false) as ever_exit
        from frozen b left join manager m on b.filing_13f=m.accession and b.cusip=m.cusip
          and b.share_class=m.share_class and b.quarter_end=m.quarter_end and b.issuer=m.issuer
          and b.manager_shares=m.shares and b.value_usd=m.value_usd and m.n=1
        left join annual_changes a on b.origin=a.origin
        left join ticker_conflicts t on b.origin=t.origin
        left join cusip_conflicts u on b.origin=u.origin
        left join adverse e on b.origin=e.origin
    """).df()
    db.unregister("frozen")
    x = x.merge(evidence, on="origin", how="left")
    events = pd.read_csv(
        Path(__file__).parents[1] / "panel" / "transitions.csv", dtype=str
    ).rename(columns={"panel_cik": "cik"})
    events["transition_date"] = pd.to_datetime(events.event_date)
    changes = events.groupby(["cik", "ticker"], as_index=False).transition_date.min()
    x = x.merge(changes, on=["cik", "ticker"], how="left")
    sessions = pd.DatetimeIndex(db.sql("select day from calendar order by day").df().day)
    following = sessions[sessions.searchsorted(x.disclosure_day.fillna(x.first_session), side="right")]
    first = x.first_session
    x["prior_start"] = sessions[sessions.searchsorted(first) - 21]
    x["outcome_end"] = sessions[sessions.searchsorted(first) + 21]
    x["annual_replaced"] = x.newer_after.lt(first)
    x["link_reason"] = np.select(
        [
            x.manager_rows.fillna(0).astype(int).ne(1) | x.disclosure_day.isna() | first.ne(following)
            | x.disclosure_day.le(x.quarter_end) | x.manager_expires.le(first),
            ~x.eligible_date | x.ambiguous | x.available_after.ge(x.price_date)
            | ~(first - x.period).dt.days.between(0, 550),
            x.amended_after.lt(first),
            x.conflict_after.lt(first) | x.changed_after.lt(first) | x.other_cik_from.le(first),
            x.adverse_known.le(first),
            x.name.map(normalize).ne(x.issuer.map(normalize)) | x["key"].eq(""),
            x.close.isna() | ~x.close.gt(0),
            ~x.mark_error_usd.le(0.02),
        ],
        ["inactive_13f", "annual_unavailable", "annual_amended", "identity_conflict",
         "known_adverse", "name_mismatch", "missing_mark", "mark_gap"],
        default="linked",
    )
    x["linked"] = x.link_reason.eq("linked")
    # The newly published filing cannot be used to link prior sessions.
    # Require the immediately preceding quarter, not just the last observed one.
    x = x.sort_values(["candidate_id", "quarter_end"])
    fields = ["quarter_end", "first_session", "linked", "ticker", "key", "share_class",
              "manager_expires", "amended_after", "filing_13f"]
    prev = x.groupby("candidate_id")[fields].shift(1)
    x["prior_filing"] = prev.filing_13f
    x["continuous"] = (
        x.linked & prev.linked.eq(True) & prev.ticker.eq(x.ticker)
        & prev["key"].eq(x["key"]) & prev.share_class.eq(x.share_class)
        & (x.quarter_end - prev.quarter_end).dt.days.between(89, 92)
        & prev.first_session.le(x.prior_start)
        & ~prev.manager_expires.le(x.first_session)
        & ~prev.amended_after.lt(x.first_session)
    )
    return x.sort_values("origin")


def attach_sources(db, price_dir):
    """Reduce the private feeds to the exact exchange grid, including predecessor."""
    db.execute("""
        create temp table grid as
        with sessions as (select day,row_number() over(order by day) as idx from calendar)
        select b.origin,b.ticker,s.day,(s.idx-a.idx)::integer as session_offset
        from anchors b join sessions a on a.day=b.first_session
        join sessions s on s.idx between a.idx-21 and a.idx+21
    """)
    sources = {
        "legacy": ("parsed/yahoo", "ticker", "date",
                   {"close": "old_close", "adj_close": "adjusted", "volume": "old_volume"}),
        "recent": ("stock_prices", "symbol", "report_date",
                   {"close": "new_close", "volume": "new_volume"}),
        "payout": ("stock_dividend_events", "symbol", "report_date", {"amount": "cash"}),
        "factor_event": ("stock_split_events", "symbol", "report_date", {"split_factor": "factor"}),
    }
    for table, (name, ticker, day, columns) in sources.items():
        projections = ", ".join(
            f"min(r.{source})::{'varchar' if dest == 'factor' else 'double'} as {dest}"
            for source, dest in columns.items()
        )
        db.execute(f"""
            create temp table {table} as select g.origin,g.session_offset,
              count(*) as n_{table},{projections}
            from read_parquet(?) r join grid g
              on r.{ticker}=g.ticker and cast(r.{day} as date)=g.day
            where r.{day} between '2014-01-01' and '2020-04-02'
            group by g.origin,g.session_offset
        """, [str(price_dir / (name + ".parquet"))])


def daily(db):
    # Both price histories are already split-adjusted, often to different
    # vintages. Compare like returns and notional volume, never reapply a split.
    db.execute("""
        create temp table observations as
        select g.*,old_close,old_volume,adjusted,new_close,new_volume,cash,factor,
          case
            when n_legacy is null or n_recent is null then 'missing_quote'
            when n_legacy!=1 or n_recent!=1 then 'duplicate_quote'
            when not coalesce(old_close>0 and new_close>0 and adjusted>0
              and old_volume>0 and new_volume>0
              and isfinite(old_close+new_close+adjusted+old_volume+new_volume),false)
              then 'invalid_quote'
            when abs((old_close*old_volume)/(new_close*new_volume)-1)>.001
              then 'notional_gap'
            else 'observed' end as mark_status,
          case
            when n_factor_event is not null then 'factor_quarantine'
            when n_payout is null then 'no_cash_record'
            when n_payout=1 and cash>0 and isfinite(cash) then 'cash_record'
            else 'ambiguous_cash' end as event_status
        from grid g left join legacy using(origin,session_offset)
          left join recent using(origin,session_offset)
          left join payout using(origin,session_offset)
          left join factor_event using(origin,session_offset)
    """)
    return db.sql("""
        with pairs as (
          select *, lag(old_close) over w old_base, lag(new_close) over w new_base,
            lag(adjusted) over w adj_base,lag(mark_status) over w base_status
          from observations window w as (partition by origin order by session_offset)
        ), comparable as (
          select *,adjusted/nullif(adj_base,0) as gross,
            abs(old_close/nullif(old_base,0)-new_close/nullif(new_base,0))*10000 as price_gap_bp,
            case when event_status='cash_record' and new_base>cash then new_close/(new_base-cash)
                 when event_status='no_cash_record' then new_close/nullif(new_base,0) end as vendor_gross
          from pairs
        ), classified as (
          select p.*,b.candidate_id,b.quarter_end,b.cik,b.cusip,b.first_session,
            abs(gross-vendor_gross)*10000 as distribution_gap_bp,
            case
              when not b.linked then 'unlinked'
              when session_offset<=0 and not b.continuous then 'prior_identity_gap'
              when p.day>=b.adverse_effective or p.day>=b.transition_date then 'retrospective_event'
              when p.day>=b.manager_expires or p.day>b.amended_after then 'expired_document'
              when p.day>b.changed_after or p.day>b.conflict_after
                or p.day>=b.other_cik_from then 'identity_change'
              when mark_status!='observed' then mark_status
              when session_offset=-21 then 'predecessor'
              when base_status!='observed' then 'predecessor_gap'
              when event_status in ('factor_quarantine','ambiguous_cash') then event_status
              when not coalesce(isfinite(gross) and gross>0 and isfinite(vendor_gross)
                and vendor_gross>0 and isfinite(price_gap_bp),false) then 'invalid_basis'
              when price_gap_bp>5 then 'price_return_gap'
              when abs(gross-vendor_gross)*10000>5 then 'distribution_gap'
              else 'matched' end as quality_reason
          from comparable p join anchors b using(origin)
        )
        select origin,candidate_id,quarter_end,cik,cusip,ticker,first_session,day,session_offset,
          mark_status,event_status,cash,factor,price_gap_bp,distribution_gap_bp,quality_reason,
          case when quality_reason='matched' then gross-1 end as total_return,
          case when quality_reason='matched' then old_close*old_volume end as dollar_volume
        from classified order by origin,session_offset
    """)


def quarters(db, x, daily_path):
    # No partial windows. Keep labels distinct from the availability of
    # lookback features so outcome attrition can be measured separately.
    windows = db.sql("""
        with stats as (
          select origin, count(total_return) filter(where session_offset<=0) as prior_days,
            count(total_return) filter(where session_offset>0) as outcome_days,
            product(1+total_return) filter(where session_offset<=0)-1 as prior_r,
            product(1+total_return) filter(where session_offset>0)-1 as future_r,
            stddev_samp(total_return) filter(where session_offset<=0) as vol,
            median(dollar_volume) filter(where session_offset<=0) as activity,
            median(1e6*abs(total_return)/dollar_volume) filter(where session_offset<=0) as impact,
            count(*) filter(where cash>0 and session_offset>0) as dividend_days,
            count(*) filter(where cash>0 and session_offset between -20 and 0) as prior_dividend_days,
            count(*) filter(where factor is not null and session_offset>-21) as factor_days,
            count(*) filter(where mark_status='missing_quote' and session_offset>0) as missing_quotes,
            first(quality_reason order by session_offset)
              filter(where session_offset>0 and quality_reason!='matched') as first_outcome_gap,
            first(quality_reason order by session_offset)
              filter(where session_offset between -20 and 0 and quality_reason!='matched') as first_prior_gap
          from read_parquet(?) group by origin
        )
        select * exclude(prior_r,future_r,vol,activity,impact),
          prior_days=21 as prior_complete,outcome_days=21 as outcome_complete,
          case when prior_days=21 then prior_r end as prior_return,
          case when outcome_days=21 then future_r end as forward_return,
          case when prior_days=21 then vol end as prior_volatility,
          case when prior_days=21 then activity end as prior_activity,
          case when prior_days=21 then impact end as prior_impact
        from stats
    """, params=[str(daily_path)]).df()
    q = x.merge(windows, on="origin", how="left")
    q["return_eligible"] = q.linked & q.prior_complete & q.outcome_complete
    q["independent"] = False
    q["tier"] = np.select(
        [q.return_eligible, q.linked], ["return_eligible", "linked"], default="candidate"
    )
    # This is an outcome column only, conditioned on complete observations.
    observed = q.forward_return.where(q.return_eligible).groupby(q.first_session)
    q["matched_benchmark_return"] = observed.transform("mean").where(q.return_eligible)
    q["matched_benchmark_count"] = observed.transform("count")
    return q


def counts(df):
    return dict(rows=len(df), ciks=int(df.cik.nunique()), sic2=int(df.sic2.nunique()))


def summary(q, daily_reasons):
    usable = q[q.return_eligible]
    freq = usable.groupby("cik").size().reindex(q.cik.unique(), fill_value=0)

    def distribution(column):
        return {str(k): int(v) for k, v in column.value_counts().items()}

    def coverage(frame):
        return {
            label: counts(frame[frame[label]])
            for label in ("candidate", "linked", "return_eligible", "independent")
        }

    return {
        "scope": "Vanguard 2014-2019 non-index candidate quarters, 21 XNYS returns per side of first NY eligible close",
        "policy": {
            "decision": "NO_ACTION",
            "upstream_independent": False,
            "sources": "SEC 10-K, 13F and issuer filings, Yahoo via Jacksoncrow and defeatbeta",
            "candidate": "Frozen historical candidates. No eligibility filter uses future outcomes.",
            "linked": "Provisional name, CIK, CUSIP, original accession, dated conflict/expiry and 2 cent mark agreement. Archive basis is retrospective.",
            "prior_complete": "Adjacent same class, name, CIK, CUSIP and ticker with active prior mark plus all 21 matched daily returns through anchor close.",
            "outcome_complete": "Current link plus all 21 matched subsequent daily returns. No exit payment imputation.",
            "return_eligible": "Both windows complete, for descriptive research only. Never use this retrospective flag for formation.",
            "cash": "Adjusted close ratio vs close/(previous close - cash) on recorded ex-dates. Else compare to price ratio, preserving absent events as null. Positive factor records are not reapplied.",
            "daily": "Positive prices and volumes in both archives, dollar volume gap <=0.1%, price and adjustment gaps <=5 bp. Quarantine recorded factors and ambiguous cash.",
            "activity": "Prior median daily nominal USD volume; impact is median absolute daily return per million dollars; volatility is sample daily SD.",
            "benchmark": "Ex post same-origin equal weight on complete pairs, including self. Not a market index.",
            "annual": "Quarter-mark vintage retained. annual_replaced signals subsequent public originals by anchor. Amendments expire the original, never backfill.",
            "limits": "One manager, reconstructed membership, SEC prefix hints, shared Yahoo upstream, incomplete events and missing terminal returns. Repeated CIKs can cross size bands. Adverse flags use targeted later evidence only for attrition reporting.",
        },
        "tiers": coverage(q),
        "by_size": {str(k): coverage(f) for k, f in q.groupby("size_band")},
        "by_anchor": {str(day.date()): coverage(f) for day, f in q.groupby("first_session")},
        "link_reasons": distribution(q.link_reason),
        "daily_reasons": daily_reasons,
        "prior_first_failure": distribution(q.first_prior_gap),
        "outcome_first_failure": distribution(q.first_outcome_gap),
        "coverage": {
            "adjacent_link": counts(q[q.continuous]),
            "complete_prior": counts(q[q.prior_complete]),
            "complete_forward": counts(q[q.outcome_complete]),
            "missing_outcome_after_complete_prior": counts(q[q.prior_complete & ~q.outcome_complete]),
            "linked_missing_outcome": counts(q[q.linked & ~q.outcome_complete]),
            "at_least_one_missing_future_quote": counts(q[q.missing_quotes.gt(0)]),
            "reported_future_dividend": coverage(q[q.dividend_days.gt(0)]),
            "eligible_future_dividend_days": int(usable.dividend_days.sum()),
            "eligible_prior_dividend_days": int(usable.prior_dividend_days.sum()),
            "factor_windows": coverage(q[q.factor_days.gt(0)]),
            "annual_replaced": coverage(q[q.annual_replaced]),
            "annual_amendment_within_window": coverage(q[q.amended_after.lt(q.outcome_end)]),
            "targeted_chapter11_ever": coverage(q[q.ever_chapter11]),
            "targeted_exit_ever": coverage(q[q.ever_exit]),
            "negative": {field: coverage(q[q[field].lt(0)])
                         for field in ("net_income", "equity", "cfo", "fcf_proxy")},
        },
        "eligible_quarters_per_cik": {
            "none": int(freq.eq(0).sum()), "one": int(freq.eq(1).sum()),
            "two_or_three": int(freq.between(2, 3).sum()),
            "four_to_seven": int(freq.between(4, 7).sum()),
            "eight_or_more": int(freq.ge(8).sum()),
        },
    }


def run(root, output):
    root, output = Path(root), Path(output)
    output.mkdir(parents=True, exist_ok=False)
    destination = output / "daily.parquet"
    with duckdb.connect(str(root / "db/verified.duckdb"), read_only=True) as db:
        db.execute("set threads=2; set memory_limit='1450MB'; set preserve_insertion_order=false")
        db.execute("set temp_directory=?", [str(output / "spill")])
        x = origins(db, root / "follow/sealed/broad.parquet")
        db.register("anchors", x)
        attach_sources(db, root / "priceslab")
        daily(db).write_parquet(str(destination), compression="zstd")
        q = quarters(db, x, destination)
        q.to_parquet(output / "quarters.parquet", index=False, compression="zstd")
        reasons = dict(db.sql("""
            select quality_reason,count(*) from read_parquet(?) group by quality_reason
        """, params=[str(destination)]).fetchall())
    result = summary(q, reasons)
    (output / "summary.json").write_text(
        json.dumps(result, allow_nan=False, indent=2, sort_keys=True) + "\n"
    )
    return result


# This coverage audit consumes the frozen data. It never calls run() above.
def _driver_clock(x, reports):
    """Latest visible FY first, expiry second. Never backfill a censored record."""
    if reports.duplicated(["cik", "accession"]).any() or reports.duplicated(
        ["cik", "fiscal_end"]
    ).any():
        raise ValueError("ambiguous annual drivers")
    y = x.copy()
    y["same_issuer"] = y.cik.isin(reports.cik)
    docs = reports[["cik", "accession", "available_from", "censor_from", "fiscal_end",
                    "filed", "accepted"]].rename(columns={"accession": "annual"})
    visible = y[["row_id", "cik", "day"]].merge(docs, on="cik")
    visible = visible[visible.available_from <= visible.day]
    latest = visible.groupby("row_id").fiscal_end.max()
    y = y.merge(docs, how="left", left_on=["cik", "accession"], right_on=["cik", "annual"],
                validate="many_to_one")
    y["live_accession"] = (
        y.available_from.le(y.day) & y.filed.lt(y.available_from)
        & y.accepted.lt(y.available_from) & y.fiscal_end.le(y.filed)
        & (y.censor_from.isna() | y.censor_from.gt(y.day))
    )
    y["latest_live"] = y.live_accession & y.fiscal_end.eq(y.row_id.map(latest))
    y["dated_driver"] = y.latest_live & ~y.annual_replaced
    return y


def _bounded(e, path):
    low, middle, high = (e[path + "_" + key] for key in ("p05", "p50", "p95"))
    return (
        e[path + "_status"].eq("priced") & e[path + "_interval_status"].eq("conditional_scenarios")
        & np.isfinite(e[path + "_per_share"]) & np.isfinite(low)
        & low.le(middle) & middle.le(high) & np.isfinite(high)
    )


def _review_sources(db):
    db.execute("""
        create temp table schedule as
          select day,lead(day) over(order by day) as as_of,
            row_number() over(order by day) as seq from calendar;
        create temp table notices as
          select security_id,cik,cusip,share_class,quarter_end::date as mark,
            timezone('America/New_York',accepted)::date as disclosed,
            timezone('America/New_York',valid_until)::date as expires,
            mark_error_usd,accession as manager_filing,
            count(*) over(partition by security_id,timezone('America/New_York',accepted)::date) as reports
          from links;
    """)


def _candidate_coverage(db):
    # A historical issuer may join an index years later. Neither that spell
    # nor its security prices establish a class link at the earlier anchor.
    return db.sql("""
        with active as (
          select a.row_id,i.security_id,i.cik,i.accession,i.collision
          from cohort_origins a join identities i on a.cik=i.cik
          where i.start_date<=a.day and (i.end_date is null or i.end_date>=a.day)
            and i.available_after<a.day
          qualify dense_rank() over(partition by a.row_id,i.security_id
                                     order by i.available_after desc)=1
        ), keys as (
          select a.row_id,count(i.security_id) as spells,
            count(*) filter(where i.accession=a.accession and not i.collision) as active_filings,
            count(*) filter(where i.accession=a.accession and not i.collision and h.reports=1
              and h.cik=a.cik and h.cusip=a.cusip and h.share_class=a.share_class
              and (h.expires is null or h.expires>a.day) and h.mark_error_usd<=.02
              and a.day::date-h.mark between 0 and 550) as active_classes
          from cohort_origins a left join active i using(row_id)
          asof left join notices h on i.security_id=h.security_id and a.day>h.disclosed
          group by a.row_id
        ), observations as (
          select d.candidate_id,d.cik,d.cusip,b.share_class,d.day,d.first_session
          from candidate_days d join quarters_data b
            using(origin,cik,cusip,candidate_id,first_session)
          where d.quality_reason='matched' and isfinite(d.total_return) and d.total_return>-1
        ), days as (
          select a.row_id,s.day,count(o.day)=1 as matched,
            count(f.date)=1 and bool_and(isfinite(f."Mkt-RF"+f.RF)
              and f."Mkt-RF"+f.RF>-1) as french
          from cohort_origins a join schedule z on z.day=a.day
          join schedule s on s.seq between z.seq-125 and z.seq
          left join observations o on o.candidate_id=a.candidate_id
            and o.cik=a.cik and o.cusip=a.cusip and o.share_class=a.share_class
            and o.day=s.day and o.first_session<=a.day
          left join ff_ff5_daily f on f.date=s.day
          group by a.row_id,s.day
        ), histories as (
          select row_id,count(*) filter(where matched and french) as paired_sessions
          from days group by row_id
        )
        select k.row_id,k.spells=1 and k.active_filings=1 as active_spell,
          k.spells=1 and k.active_classes=1 as same_class,
          h.paired_sessions,h.paired_sessions=126 as complete_126
        from keys k join histories h using(row_id)
    """).df()


def _index_paths(db):
    # One predecessor plus 126 exchange closes ending at observed_on. An
    # earlier usable quote, later filing or another security is never spliced in.
    return db.sql("""
        with grid as (
          select a.row_id,a.cik,a.security_id,a.day as observed_on,z.as_of,
                 s.day,s.seq-z.seq as session_offset
          from estimates_data a join schedule z on z.day=a.day
          join schedule s on s.seq between z.seq-126 and z.seq
        ), prices as (
          select g.*,d.archive_adjusted as adjusted,d.archive_close as price,
            f."Mkt-RF"+f.RF as market_return,
            coalesce(q.linked_adjusted_day,false) as linked_day,
            l.cusip,l.share_class,l.manager_filing,
            coalesce(l.cik=g.cik and l.reports=1 and l.mark_error_usd<=.02
              and g.day::date-l.mark between 0 and 550
              and (l.expires is null or g.day<l.expires),false) as live_class
          from grid g
          left join daily d on d.security_id=g.security_id and d.day=g.day
          left join ff_ff5_daily f on f.date=g.day
          left join day_quality q on q.security_id=g.security_id and q.date=g.day
          asof left join notices l on l.security_id=g.security_id and g.day>l.disclosed
        )
        select p.*,i.accession as active_accession,
          coalesce(i.cik=p.cik and not i.collision and i.start_date<=p.day
            and (i.end_date is null or p.day<=i.end_date)
            and p.day::date-i.period::date between 0 and 550,false) as live_issuer
        from prices p asof left join identities i
          on p.security_id=i.security_id and p.day>i.available_after
        order by p.row_id,p.day
    """).df()


def _windows(paths, estimates):
    if paths.duplicated(["row_id", "day"]).any():
        raise ValueError("ambiguous historical mark")
    p = paths.sort_values(["row_id", "day"]).copy()
    groups = p.groupby("row_id")
    head = p[p.session_offset.eq(0)].set_index("row_id")
    marks = p.adjusted.where(np.isfinite(p.adjusted) & p.adjusted.gt(0))
    p["stock_return"] = marks / marks.groupby(p.row_id).shift() - 1
    p["class_match"] = (
        p.live_issuer & p.live_class & p.cusip.eq(p.row_id.map(head.cusip))
        & p.share_class.eq(p.row_id.map(head.share_class))
    )
    head = p[p.session_offset.eq(0)].set_index("row_id")
    good = np.isfinite(p.stock_return) & p.stock_return.gt(-1)
    market = np.isfinite(p.market_return) & p.market_return.gt(-1)
    p["paired"] = good & market & p.session_offset.gt(-126)
    p["linked_pair"] = p.paired & p.linked_day
    stats = groups.agg(
        sessions=("day", "size"), paired_sessions=("paired", "sum"),
        linked_sessions=("linked_pair", "sum"), class_marks=("class_match", "sum"),
        distinct_offsets=("session_offset", "nunique"), first_offset=("session_offset", "min"),
        last_offset=("session_offset", "max"),
    )
    cols = ["as_of", "active_accession", "cusip", "share_class", "manager_filing",
            "linked_day", "class_match", "price"]
    y = estimates.merge(stats.join(head[cols].rename(columns={"price": "archive_price"})),
                        left_on="row_id", right_index=True, how="left", validate="one_to_one")
    y["complete_126"] = (
        y.sessions.eq(127) & y.distinct_offsets.eq(127) & y.first_offset.eq(-126)
        & y.last_offset.eq(0) & y.paired_sessions.eq(126) & y.as_of.gt(y.day)
    )
    y["same_class_126"] = y.complete_126 & y.class_marks.eq(127)
    y["quality_126"] = y.complete_126 & y.linked_sessions.eq(126)
    y["origin_alignment"] = (
        y.dated_driver & y.active_accession.eq(y.accession)
        & y.class_match.eq(True) & y.linked_day.eq(True)
        & y.archive_price.gt(0) & np.isclose(y.archive_price, y.price, rtol=1e-9, atol=0)
    )
    y["provisional_chain"] = y.origin_alignment & y.bounded_forecast & y.same_class_126
    y["screened_chain"] = y.provisional_chain & y.quality_126
    return y, p


def _coverage(frame, flags):
    def size(rows):
        return {"origins": len(rows), "issuers": int(rows.cik.nunique())}

    return {"all": size(frame), **{k: size(frame[frame[k]]) for k in flags}}


def align(database, data, estimates, output):
    """Write descriptive overlap and risk coverage only, without changing the source population."""
    database, data, estimates, output = map(Path, (database, data, estimates, output))
    inputs = dict(
        database=database, estimates=estimates, drivers=data / "drivers/drivers.parquet",
        quarters_data=data / "cohort/quarters.parquet", candidate_days=data / "cohort/daily.parquet",
        day_quality=data / "quality/daily.parquet",
    )
    drivers = pd.read_parquet(inputs["drivers"])
    e = pd.read_parquet(estimates)
    if e.duplicated(["security_id", "day"]).any():
        raise ValueError("ambiguous estimate")
    e["bounded"] = _bounded(e, "fcff") | _bounded(e, "fcfe")
    e["priced"] = e.status.isin(["fcff_only", "fcfe_only", "both"])
    e["forecast"] = e.forecast_status.eq("forecast") & np.isfinite(e.cash_forecast)
    e["bounded_forecast"] = e.bounded & e.forecast
    e["annual_replaced"] = False
    e["row_id"] = np.arange(len(e))
    estimates_input = e.drop(columns=["fiscal_end", "available_from", "accepted", "filed"])
    index = _driver_clock(estimates_input, drivers)
    for field in ("available_from", "accepted", "filed", "fiscal_end"):
        index["dated_driver"] &= index[field].eq(index.row_id.map(e.set_index("row_id")[field]))
    with duckdb.connect(str(database), read_only=True) as db:
        db.execute("set threads=2; set memory_limit='1200MB'")
        for name in ("quarters_data", "candidate_days", "day_quality"):
            db.execute(f"create temporary view {name} as select * from read_parquet({quote(inputs[name])})")
        _review_sources(db)
        cohort = db.sql("""
            select origin as row_id,candidate_id,cik,cusip,share_class,first_session as day,
              accession,annual_replaced from quarters_data where return_eligible order by origin
        """).df()
        db.register("cohort_origins", cohort)
        db.register("estimates_data", index)
        overlaps = _driver_clock(cohort, drivers).merge(
            _candidate_coverage(db), on="row_id", validate="one_to_one"
        )
        index, paths = _windows(_index_paths(db), index)
    overlaps["same_class_driver"] = overlaps.dated_driver & overlaps.same_class
    overlaps["aligned_126"] = overlaps.same_class_driver & overlaps.complete_126
    overlaps["any_estimate_issuer"] = overlaps.cik.isin(index.cik)
    keys = ["cik", "day"]
    overlaps["estimate_on_day"] = pd.MultiIndex.from_frame(overlaps[keys]).isin(
        pd.MultiIndex.from_frame(index[keys])
    )
    observed = index[index.bounded_forecast]
    summary = {
        "policy": "dated-coverage-v1", "action": "NO_ACTION", "independent_confirmation": False,
        "driver_issuers": int(drivers.cik.nunique()),
        "non_index": _coverage(overlaps, [
            "same_issuer", "live_accession", "latest_live", "dated_driver", "active_spell",
            "same_class_driver", "complete_126", "aligned_126", "any_estimate_issuer", "estimate_on_day",
        ]),
        "max_candidate_paired_sessions": int(overlaps.paired_sessions.max()),
        "historical_index": _coverage(index, [
            "dated_driver", "origin_alignment", "priced", "bounded", "forecast", "bounded_forecast",
            "complete_126", "same_class_126", "quality_126", "provisional_chain", "screened_chain",
        ]),
        "bounded_forecast": _coverage(observed, [
            "origin_alignment", "complete_126", "same_class_126", "quality_126", "screened_chain",
        ]),
        "best_linked_count_in_bounded_forecast": int(observed.linked_sessions.max()) if len(observed) else None,
        "limits": [
            "Distinct populations and repeated anchors. No pooling or ticker matching.",
            "A live accession can be older than the latest disclosure. dated_driver also rejects replacements.",
            "Candidate coverage uses matched same-class returns only from windows already released.",
            "Index coverage uses 127 consecutive adjusted closes through the anchor and 126 French Mkt-RF + RF returns. Next session is as_of.",
            "Same class requires an active historical issuer and matching unexpired manager CUSIP and class on all 127 marks.",
            "Origin alignment also needs the exact accessions, observed price and linked quote. quality_126 counts all 126 linked and adjusted days.",
            "Provisional chain adds a bounded valuation path and cash forecast. Screened chain also requires quality_126. Neither certifies independence or prospective performance.",
        ],
        "inputs_sha256": {name: digest(path) for name, path in inputs.items()},
    }
    output.mkdir(parents=True, exist_ok=False)
    for name, frame in (("overlap", overlaps), ("estimates", index), ("risk", paths)):
        frame.to_parquet(output / f"{name}.parquet", index=False, compression="zstd")
    (output / "summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    return summary


if __name__ == "__main__":
    if sys.argv[1:2] == ["align"]:
        print(json.dumps(align(*sys.argv[2:]), indent=2))
    else:
        print(json.dumps(run(*sys.argv[1:])["tiers"]))
