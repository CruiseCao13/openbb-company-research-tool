"""Retrospective discrepancy diagnostics on a private, read-only US panel.

Usage: python -m research.panel.reconciliation DATABASE NEW_DIRECTORY
Only audit.json is aggregate output. All parquet files remain private.
Categories are competing explanations, not assigned vendor fault. The screens
condition on availability and agreement and cannot certify a trading sample.
"""

import hashlib
import json
import sys
from pathlib import Path

import duckdb
import pandas as pd

# Baseline metric tolerances. Counterfactual split reapplication errors are
# reported separately and never treated as observed discrepancies.
LIMITS = {
    "ohlc_usd": 0.01,
    "close_usd": 0.01,
    "volume_rel": 0.001,
    "price_bp": 5,
    "iex_vs_marjanovic_bp": 5,
    "adjusted_bp": 5,
    "reinvest_bp": 5,
    "previous_bp": 5,
    "split_basis_bp": 5,
}


def materialize(db):
    db.execute("""create temp table candidates as
      with prior as (
        select security_id,timezone('America/New_York',accepted)::date disclosed,
        timezone('America/New_York',valid_until)::date expiry,
        quarter_end::date mark,cik,cusip,
        count(*) over (partition by security_id,timezone('America/New_York',accepted)::date) link_count
        from links
        qualify row_number() over(partition by security_id,timezone('America/New_York',accepted)::date
            order by accepted desc,accession,cik,cusip)=1
      ), collisions as (
        select security_id,min(available_after) as first_collision from identities where collision group by 1
      ), events as (
        select ticker,try_cast(event_date as date) day_event,string_agg(distinct event_type,',' order by event_type) filing_event
        from issuer_events group by 1,2
      ), grid as (
        select c.*,d.security_id,coalesce(c.date>k.first_collision,false) collision,e.filing_event
        from comparisons c join daily d on d.ticker=c.ticker and d.day=c.date
        left join collisions k using(security_id)
        left join events e on e.ticker=c.ticker and e.day_event=c.date
      )
      select g.*,l.cik,l.cusip,l.disclosed,l.expiry,l.mark,
        coalesce(l.link_count>1,false) ambiguous_link,
        coalesce(l.link_count=1 and l.cik is not null and l.cusip is not null
         and g.date-l.mark between 0 and 550 and (l.expiry is null or l.expiry>g.date)
         and not g.collision,false) as prior_link
      from grid g asof left join prior l on g.security_id=l.security_id and g.date>l.disclosed""")
    count, unique = db.sql(
        "select count(*),count(distinct(ticker,date)) from candidates"
    ).fetchone()
    if (
        count != unique
        or count != db.sql("select count(*) from comparisons").fetchone()[0]
    ):
        raise ValueError("ambiguous daily/spell join")
    db.execute("""create temp table tests as
      with metrics as (
        select security_id,ticker,date,cik,cusip,disclosed,expiry,mark,prior_link,ambiguous_link,collision,
        filing_event,s_split_factor,split_ratio,d_amount,
        ohlc_usd,close_usd,volume_rel,price_bp,iex_vs_marjanovic_bp,adjusted_bp,
        reinvest_bp,previous_bp,split_basis_bp,iex_with_factor_bp,second_split_error_bp,
        i_close,y_close,m_close,h_close,y_adj_close,i_volume,y_volume,h_volume,
        r_h_close,r_y_adj_close,r_m_close,reinvested,prior_adjusted,
        i_close/nullif(y_close,0) level_ratio,
        case when prev_h_close>0 and h_close>0 and r_y_adj_close>-1
            then prev_h_close-h_close/(1+r_y_adj_close) end implied_distribution,
        case when prev_h_close>0 and h_close>0 and coalesce(d_amount,0)>=0
            then (h_close+coalesce(d_amount,0))/prev_h_close-1 end recomputed,
        count(*) filter (where price_bp>5) over(partition by date) n_cross,
        count(price_bp) over(partition by date) n_comparable
        from candidates
      )
      select *,
        lag(y_volume) over w as prev_vol,lead(y_volume) over w as next_vol,
        lag(y_close) over w as before_close,lead(y_close) over w as after_close,
        lag(level_ratio) over w as before_ratio,lead(level_ratio) over w as after_ratio,
        lag(implied_distribution) over w as before_implied,lead(implied_distribution) over w as after_implied,
        lag(d_amount) over w as before_div,lead(d_amount) over w as after_div,
        lag(s_split_factor) over w as prev_factor,lead(s_split_factor) over w as next_factor,
        lag(close_usd) over w as prev_diff
      from metrics window w as (partition by security_id order by date)""")
    db.execute("drop table candidates")


def classify(db):
    failures = ",".join(f"case when {k}>{v} then '{k}' end" for k, v in LIMITS.items())
    availability = " and ".join(f"isfinite({k})" for k in LIMITS)
    return db.sql(f"""with diagnostics as (
      select *,
        list_filter([{failures}], x->x is not null) failed,
        coalesce(({availability}),false) complete,
        coalesce(s_split_factor is not null and split_ratio>0 and
          (split_ratio=round(split_ratio) or 1/split_ratio=round(1/split_ratio)),false) simple_factor,
        coalesce(price_bp>5 and n_cross>=10 and n_cross>=0.05*n_comparable,false) crowded_date,
        coalesce(close_usd>.01 and (
           (abs(i_close-before_close)<=.01 and abs(i_volume/nullif(prev_vol,0)-1)<=.001)
           or (abs(i_close-after_close)<=.01 and abs(i_volume/nullif(next_vol,0)-1)<=.001)),false) possible_session_shift,
        coalesce((d_amount>.01 and previous_bp>5 and
          least(abs(d_amount-before_implied),abs(d_amount-after_implied))<=.005) or
          (implied_distribution>.01 and previous_bp>5 and
           least(abs(implied_distribution-before_div),abs(implied_distribution-after_div))<=.005),false) possible_dividend_shift,
        coalesce(close_usd>.01 and abs(level_ratio-1)>.001 and
          abs(level_ratio/nullif(before_ratio,0)-1)<=.0005 and
          abs(level_ratio/nullif(after_ratio,0)-1)<=.0005,false) persistent_scale,
        coalesce(volume_rel>.001 and abs(level_ratio*i_volume/nullif(y_volume,0)-1)<=.001,false) offsetting_scale,
        coalesce(price_bp>5 and close_usd<=.01 and prev_diff>.01,false) prior_price_carry,
        abs((recomputed-r_y_adj_close)*10000) total_gap_bp
      from tests),
      labels as (select *,len(failed)>0 as disputed,
        case when len(failed)=0 then case when complete then 'within_tolerances' else 'incomplete_no_observed_gap' end
        when collision or ambiguous_link then 'identity_conflict'
        when filing_event is not null then 'issuer_event_same_day'
        when s_split_factor is not null and d_amount>0 then 'cash_and_factor_same_day'
        when simple_factor then 'whole_or_reciprocal_factor'
        when s_split_factor is not null then 'other_reported_factor'
        when possible_session_shift then 'possible_quote_day_shift'
        when possible_dividend_shift then 'possible_cash_day_shift'
        when d_amount>0 and reinvest_bp>5 and previous_bp<=5 then 'dividend_convention_candidate'
        when d_amount>0 and (previous_bp>5 or reinvest_bp>5 or adjusted_bp>5) then 'cash_day_unresolved'
        when d_amount>0 and iex_vs_marjanovic_bp>5 and adjusted_bp<=5 then 'price_vs_total_on_cash_day'
        when prev_factor is not null or next_factor is not null then 'adjacent_factor'
        when prior_price_carry then 'prior_price_carry'
        when crowded_date then 'clustered_quote_divergence'
        when persistent_scale and offsetting_scale then 'inverse_price_volume_scale'
        when persistent_scale then 'persistent_price_scale'
        when price_bp>5 or split_basis_bp>5 then 'possible_vendor_or_mapping_error'
        when previous_bp>5 or reinvest_bp>5 or adjusted_bp>5 or iex_vs_marjanovic_bp>5 then 'unresolved_adjustment'
        when volume_rel>.001 and ohlc_usd<=.01 then 'volume_only_or_rounding'
        when volume_rel>.001 then 'volume_or_quote_basis'
        else 'unresolved_price_level' end as category
      from diagnostics),
      flags as (select *,complete and not disputed and not collision and not ambiguous_link
        and filing_event is null and s_split_factor is null and (d_amount is null or d_amount>0)
        and coalesce(i_volume>0 and y_volume>0 and i_close>0 and y_close>0 and h_volume>0 and h_close>0 and m_close>0 and y_adj_close>0,false) as strict_day from labels)
      select security_id,ticker,date,cik,cusip,disclosed,mark,expiry,prior_link,collision,ambiguous_link,filing_event,
        d_amount,s_split_factor,split_ratio,simple_factor,failed,complete,disputed,category,strict_day,
        strict_day and prior_link as linked_day,possible_session_shift,possible_dividend_shift,crowded_date,
        persistent_scale,offsetting_scale,prior_price_carry,level_ratio,implied_distribution,
        ohlc_usd,close_usd,volume_rel,price_bp,iex_vs_marjanovic_bp,adjusted_bp,
        reinvest_bp,previous_bp,split_basis_bp,iex_with_factor_bp,second_split_error_bp,
        recomputed as reinvested,r_y_adj_close,r_m_close,total_gap_bp
      from flags order by security_id,date""")


def monthly(db):
    # All constituent sessions required, including a valid predecessor for day 1.
    return db.sql("""with expected as (
       select date_trunc('month',day) month_start,count(*) as sessions from calendar group by 1
    ), combined as (
       select security_id,ticker,date_trunc('month',date) month_start,count(*) n,
       count(*) filter(where reinvested>-1 and r_y_adj_close>-1 and r_m_close>-1) covered,
       exp(sum(ln(1+reinvested)) filter(where reinvested>-1))-1 as reinvested_return,
       exp(sum(ln(1+r_y_adj_close)) filter(where r_y_adj_close>-1))-1 as yahoo_return,
       exp(sum(ln(1+r_m_close)) filter(where r_m_close>-1))-1 as marjanovic_return,
       bool_and(strict_day) as strict_month,bool_and(linked_day) as linked_month,
       count(*) filter(where d_amount>0) as cash_days
       from checked group by 1,2,3)
       select *,abs(reinvested_return-yahoo_return)*1e4 as yahoo_gap_bp,
        abs(reinvested_return-marjanovic_return)*1e4 as other_gap_bp
       from combined join expected using(month_start)
       where n=sessions and covered=n order by security_id,month_start""")


def report(db):
    totals = (
        db.sql("""select count(*) n,count(*) filter(where disputed) issues,
        count(*) filter(where not complete) incomplete,
        sum(len(failed)) failures,count(*) filter(where complete and not disputed) all_within,
        count(*) filter(where strict_day) strict_days,count(*) filter(where linked_day) linked_days,
        count(*) filter(where prior_link) prior_links,
        count(*) filter(where collision or ambiguous_link) id_conflict_rows,
        count(*) filter(where possible_session_shift) session_shift_hints,
        count(*) filter(where possible_dividend_shift) cash_shift_hints,
        count(*) filter(where crowded_date) clustered_price_return_gaps,
        count(*) filter(where filing_event is not null) issuer_event_days,
        count(*) filter(where d_amount=0) zero_cash_records,
        count(*) filter(where total_gap_bp is not null) reinvested_pairs,
        count(*) filter(where total_gap_bp>5) reinvestment_gaps,
        max(abs(total_gap_bp-reinvest_bp)) formula_gap_bp
        from checked""")
        .df()
        .iloc[0]
        .to_dict()
    )
    counts = {k: int(v) for k, v in totals.items() if k != "formula_gap_bp"}
    categories = dict(
        db.sql("select category,count(*) from checked group by 1 order by 1").fetchall()
    )
    by_field = {}
    for col, limit in LIMITS.items():
        groups = dict(
            db.sql(
                "select category,count(*) from checked where list_contains(failed,?) group by 1 order by 1",
                params=[col],
            ).fetchall()
        )
        n, gaps = db.sql(
            f"select count({col}),count(*) filter(where {col}>{limit}) from comparisons"
        ).fetchone()
        if sum(groups.values()) != gaps:
            raise ValueError("unassigned " + col)
        by_field[col] = {"compared": n, "limit": limit, "gaps": gaps, "groups": groups}
    if (
        sum(categories.values()) != counts["n"]
        or sum(v["gaps"] for v in by_field.values()) != counts["failures"]
    ):
        raise ValueError("reconciliation counts")
    compounded = {}
    for tag, cond in [
        ("all", "true"),
        ("cash_months", "cash_days>0"),
        ("strict", "strict_month"),
        ("linked", "linked_month"),
    ]:
        row = (
            db.sql(f"""select count(*) n,count(distinct ticker) tickers,
          count(*) filter(where yahoo_gap_bp>5) yahoo_above_5bp,
          count(*) filter(where other_gap_bp>5) marjanovic_above_5bp,
          median(yahoo_gap_bp) yahoo_median_bp,median(other_gap_bp) marjanovic_median_bp
          from full_months where {cond}""")
            .df()
            .iloc[0]
            .to_dict()
        )
        compounded[tag] = {
            k: (None if pd.isna(v) else float(v) if k.endswith("_bp") else int(v))
            for k, v in row.items()
        }
    return {
        "period": "2013-2017",
        "counts": counts,
        "category": categories,
        "by_field": by_field,
        "full_issuer_months": compounded,
        "daily_formula_max_difference_bp": totals["formula_gap_bp"],
        "action": "NO_ACTION",
        "verified_independent": False,
        "limits": [
            "Primary categories are priority-ordered hypotheses. The private failed list retains every metric breach.",
            " +/-1 session matches and future data are retrospective diagnostics only. Do not condition decisions on them.",
            "HF close plus reported dividend, missing events provisionally zero. No second split adjustment.",
            "Yahoo adjusted history and HF actions share upstream. Marjanovic upstream unknown.",
            "No universal identity, transaction cost, terminal payment or action validation.",
            "Strict requires all nine metrics in bounds, positive source prices and volumes, no collision, no reported factor, no zero cash record, no issuer event. Linked adds a preceding live 13F match <=550 days old.",
        ],
    }


def quote(path):
    return "'" + str(path).replace("'", "''") + "'"


def run(database, out):
    out.mkdir(parents=True, exist_ok=False)
    with duckdb.connect(str(database), read_only=True) as db:
        db.execute("set threads=1; set memory_limit='1550MB'")
        db.execute("set temp_directory=?", [str(out / "spill")])
        materialize(db)
        classify(db).write_parquet(str(out / "daily.parquet"), compression="zstd")
        db.execute(
            "create temporary view checked as select * from read_parquet("
            + quote(out / "daily.parquet")
            + ")"
        )
        monthly(db).write_parquet(str(out / "monthly.parquet"), compression="zstd")
        db.execute(
            "create temporary view full_months as select * from read_parquet("
            + quote(out / "monthly.parquet")
            + ")"
        )
        result = report(db)
    with database.open("rb") as f:
        result["input_sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
    (out / "audit.json").write_text(
        json.dumps(result, allow_nan=False, indent=2) + "\n"
    )
    return result


if __name__ == "__main__":
    print(run(Path(sys.argv[1]), Path(sys.argv[2]))["counts"])
