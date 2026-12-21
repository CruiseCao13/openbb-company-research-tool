"""Classify frozen quote disagreements without changing quotes or historical studies.

Use python -m research.data.discrepancies DATABASE QUALITY_DIRECTORY NEW_DIRECTORY.
All parquet outputs are private. Summary counts describe retrospective coverage.
No conversion of a coverage flag into an independent check or a trading input.
"""

import json
import sys
from pathlib import Path

import duckdb
import numpy as np

from ..core.finance import total_wealth
from ..panel.build import checked
from ..panel.checks import digest
from ..panel.reconciliation import LIMITS, quote

PAIRS = {
    "iex_vs_jacksoncrow_yahoo": ("ohlc_usd", "close_usd", "volume_rel", "price_bp"),
    "iex_vs_marjanovic": ("iex_vs_marjanovic_bp",),
    "marjanovic_vs_jacksoncrow_yahoo": ("adjusted_bp",),
    "hf_yahoo_vs_jacksoncrow_yahoo": ("reinvest_bp", "previous_bp", "split_basis_bp"),
}
MIXED = "iex_vs_marjanovic_bp"


def _days(db):
    # The amount and denominator use the same share basis. Compare returns,
    # never add a dollar distribution to another archive's differently scaled price.
    # Calendar, ticker-spell keys, source gaps and old masks are immutable inputs.
    bp = LIMITS[MIXED]
    db.execute(f"""
        create temporary table decisions as
        with sources as (
            select q.security_id, q.ticker, q.date, year(q.date) as vintage,
                q.category as legacy_reason, q.failed, q.disputed, q.complete,
                q.strict_day, q.prior_link, q.linked_day, q.collision, q.ambiguous_link,
                coalesce(q.d_amount>0 and isfinite(q.d_amount),false) as cash_day,
                q.s_split_factor is not null as factor_day,
                q.filing_event is not null as event_day,
                q.possible_session_shift, q.possible_dividend_shift,
                q.offsetting_scale, q.persistent_scale, q.crowded_date,
                coalesce(c.i_volume>0 and c.y_volume>0 and c.h_volume>0
                    and c.i_close>0 and c.y_close>0 and c.h_close>0
                    and c.m_close>0 and c.y_adj_close>0,false) positive_sources,
                case when c.prev_h_close>0 and q.d_amount>0
                     then 1e4*q.d_amount/c.prev_h_close end as cash_yield_bp,
                1e4*(q.r_m_close-c.r_i_close) as observed_spread_bp,
                1e4*(q.r_m_close-q.reinvested) as cash_reconstruction_residual_bp,
                coalesce(q.s_split_factor is not null and q.price_bp>{bp}
                    and q.iex_with_factor_bp<={bp} and q.split_basis_bp<={bp}
                    and q.second_split_error_bp>{bp},false) as factor_convention_hint,
                {", ".join("q." + field for field in LIMITS)}
            from frozen_days q
            left join comparisons c on c.ticker=q.ticker and c.date=q.date
        ), differences as (
            select *, collision or ambiguous_link or event_day or factor_day as conflict,
                observed_spread_bp-cash_yield_bp as cash_bridge_residual_bp,
                list_filter(failed, x -> x like '%_bp' and x <> '{MIXED}') as other_returns
            from sources
        ), bridges as (
            select *, coalesce(cash_day and not conflict and positive_sources and complete
                and len(other_returns)=0 and observed_spread_bp>0 and cash_yield_bp>0
                and abs(cash_bridge_residual_bp)<={bp}
                and abs(cash_reconstruction_residual_bp)<={bp},false) as cash_aligned
            from differences
        ), screened as (
            select *, cash_aligned and list_contains(failed,'{MIXED}') as bridge_explained,
                case when cash_day then cash_aligned and
                    len(list_filter(failed, x -> x <> '{MIXED}'))=0
                    else strict_day end as adjusted_day
            from bridges
        ), remaining as (
            select *, case when bridge_explained then
                    list_filter(failed, x -> x <> '{MIXED}') else failed end as unresolved_fields,
                disputed and not adjusted_day as unresolved,
                case when disputed and adjusted_day then 'cash_basis_aligned'
                     when disputed then 'unresolved'
                     when adjusted_day then 'within_scope'
                     when not complete then 'coverage_gap'
                     else 'blocked_without_legacy_breach' end as resolution
            from screened
        ), labelled as (
            select *,
                case when disputed and adjusted_day then 'cash_price_vs_total_aligned'
                     when disputed and factor_convention_hint and not (collision or ambiguous_link)
                         then 'possible_factor_convention'
                     when disputed and bridge_explained then 'cash_aligned_other_fields_disputed'
                     else legacy_reason end as reason,
                case when unresolved and conflict then 'critical_identity_or_event'
                     when unresolved and len(list_filter(unresolved_fields,x->x like '%_bp'))>0
                         then 'material_return'
                     when unresolved and not complete then 'unknown_incomplete'
                     when unresolved then 'quote_or_volume'
                     when disputed then 'explained_basis'
                     when not adjusted_day then 'outside_screen'
                     else 'none' end as severity
            from remaining
        )
        select *, severity in ('critical_identity_or_event','material_return') as unresolved_material,
            not adjusted_day as quarantine, adjusted_day and prior_link as linked_adjusted_day
        from labelled
    """)


def _months(db):
    # Keep the denominator of the original full-month extract. Do not recompute
    # a return or condition the daily screen on how its month turned out.
    db.execute("""
        create temporary table months as
        with coverage as (
            select security_id, ticker, date_trunc('month',date) as month_start,
                count(*) as observed_days, bool_and(adjusted_day) as daily_ok,
                bool_and(linked_adjusted_day) as linked_ok,
                countif(disputed) as disputed_days, countif(unresolved) as unresolved_days,
                countif(unresolved_material) as material_days,
                countif(disputed and adjusted_day) as explained_days
            from decisions group by 1,2,3
        )
        select m.security_id,m.ticker,m.month_start,m.sessions,m.cash_days,
            m.strict_month,m.linked_month, c.observed_days, c.disputed_days,
            c.unresolved_days,c.material_days,c.explained_days,
            coalesce(c.daily_ok and c.observed_days=m.sessions,false) as adjusted_month,
            coalesce(c.linked_ok and c.observed_days=m.sessions,false) as linked_adjusted_month,
            m.yahoo_gap_bp, m.other_gap_bp
        from frozen_months m left join coverage c using(security_id,ticker,month_start)
    """)


def _pairs(db):
    # One entry per source pair per day with any legacy breach in that pair.
    # Numerators are not disjoint across pairs. Denominators include all rows.
    projections = []
    coverage = {}
    for label, fields in PAIRS.items():
        metrics = ", ".join(f"'{field}'" for field in fields)
        observed = [f"isfinite({field})" for field in fields]
        coverage[label] = _rows(
            db,
            f"""
            select countif({" or ".join(observed)}) as any_observed,
                countif({" and ".join(observed)}) as all_observed,
                countif(cash_day and ({" and ".join(observed)})) as cash_all_observed
            from decisions
        """,
        )[0]
        projections.append(f"""
            select security_id,ticker,date,vintage,reason,legacy_reason,severity,resolution,
                cash_day, complete, unresolved_material, '{label}' as provider_pair,
                list_filter(failed, x -> x in ({metrics})) as pair_fields,
                list_filter(unresolved_fields, x -> x in ({metrics})) as remaining_fields
            from decisions where disputed
        """)
    db.execute(
        """
        create temporary table pair_cases as select * from (
        """
        + " union all ".join(projections)
        + """
        ) p where len(pair_fields)>0
    """
    )
    return coverage


def _rows(db, sql):
    result = db.execute(sql)
    columns = [c[0] for c in result.description]
    return [dict(zip(columns, values, strict=True)) for values in result.fetchall()]


def _report(db):
    coverage = _pairs(db)
    by_pair = _rows(
        db,
        """
        select provider_pair, count(*) as disputed_pair_days, sum(len(pair_fields)) as breaches,
            countif(len(remaining_fields)=0) as aligned_pair_days,
            countif(len(remaining_fields)>0) as unresolved_pair_days,
            sum(len(remaining_fields)) as unresolved_breaches,
            countif(cash_day) as disputed_cash_days
        from pair_cases group by 1 order by 1
    """,
    )
    for row in by_pair:
        row.update(coverage[row["provider_pair"]])
    day_counts = """
        count(*) as days, countif(complete) as complete_days,
        countif(disputed) as disputed_days, countif(disputed and not complete) as disputed_incomplete,
        countif(strict_day) as strict_days,countif(adjusted_day) as adjusted_days,
        countif(linked_adjusted_day) as linked_adjusted_days,
        countif(strict_day and not adjusted_day) as newly_blocked,
        countif(not strict_day and adjusted_day) as added,
        countif(bridge_explained) as aligned_mixed_fields,
        countif(adjusted_day and disputed) as explained_days,
        countif(unresolved) as unresolved_days, countif(unresolved_material) as material_days,
        countif(quarantine) as quarantined_days,
        countif(factor_convention_hint) as factor_convention_hints
    """
    month_counts = """
        count(*) as months, countif(strict_month) as strict_months,
        countif(adjusted_month) as adjusted_months,
        countif(linked_adjusted_month) as linked_adjusted_months,
        countif(not strict_month and adjusted_month) as added,
        countif(strict_month and not adjusted_month) as newly_blocked,
        countif(explained_days>0) as months_with_explained_days,
        countif(unresolved_days>0) as months_with_unresolved_days,
        countif(material_days>0) as months_with_material_days
    """
    summaries = {}
    for key in ("reason", "legacy_reason", "vintage", "severity"):
        summaries[key] = _rows(
            db,
            f"""
            select {key},count(*) as disputed_days,count(distinct security_id) as spells,
                countif(cash_day) as cash_days,countif(adjusted_day) as explained_days,
                countif(unresolved) as unresolved_days,countif(unresolved_material) as material_days
            from decisions where disputed group by 1 order by 1
        """,
        )
    return {
        "daily": _rows(db, f"select {day_counts} from decisions")[0],
        "daily_by_cash": _rows(
            db,
            f"""
            select cash_day,{day_counts} from decisions group by 1 order by 1
        """,
        ),
        "monthly": _rows(db, f"select {month_counts} from months")[0],
        "monthly_by_cash": _rows(
            db,
            f"""
            select cash_days>0 as cash_month,{month_counts} from months group by 1 order by 1
        """,
        ),
        "disputes": summaries,
        "source_pairs": by_pair,
        "pair_metrics": PAIRS,
        "tolerances": LIMITS,
        "policy": "retrospective_quote_triage_v1",
        "action": "NO_ACTION",
        "independent_upstreams_verified": False,
        "interpretation": [
            "Each daily count refers to a security spell and date. No historical study changed.",
            "Reported cash means a positive amount. No report is not evidence of zero.",
            "On cash days require complete legacy coverage and all applicable original thresholds.",
            "Replace IEX price vs Marjanovic return by a signed cash bridge. Require positive spread,",
            "spread minus cash / preceding HF close within 5 bp, and Marjanovic minus HF cash",
            "reconstruction within 5 bp. Preserve identity, event, split and price or volume gates.",
            "This explains a difference in return definitions, without independently verifying cash.",
            "A component can align while another quote field still requires quarantine.",
            "A material case has an unresolved return breach or a disputed identity/event day.",
            "Missing fields can conceal additional risk. Other cases remain quarantined too.",
            "A month is covered when all its sessions qualify. Stored month gaps are not selectors.",
            "Coverage is retrospective, includes same-upstream Yahoo records and is not validation.",
            "Marjanovic upstream is unknown. Reasons and conversion hints do not assign fault.",
            "Pair counts overlap. Severity and reason apply to the whole day, not a single metric.",
            "Security-level details, fields and values are private. Use no screen as a trading signal.",
        ],
    }


def run(database: Path, quality: Path, out: Path) -> dict:
    """Read the sealed snapshot and write a separate set of local derived tables."""
    inputs = [database, quality / "daily.parquet", quality / "monthly.parquet"]
    hashes = {source.name: digest(source) for source in inputs}
    out.mkdir(parents=True, exist_ok=False)
    with duckdb.connect(str(database), read_only=True) as db:
        db.execute("set threads=1; set memory_limit='1100MB'")
        db.execute("set temp_directory=?", [str(out / "spill")])
        for name, path in zip(
            ("frozen_days", "frozen_months"), inputs[1:], strict=True
        ):
            db.execute(
                f"create temporary view {name} as select * from read_parquet({quote(path)})"
            )
        _days(db)
        _months(db)
        summary = _report(db)
        files = {
            "daily": "select * from decisions order by security_id,date",
            "monthly": "select * from months order by security_id,month_start",
            "pairs": "select * from pair_cases order by security_id,date,provider_pair",
            "by_security": """
                select security_id,ticker,vintage,provider_pair,reason,severity,resolution,
                    count(*) as disputed_pair_days, sum(len(pair_fields)) as breaches,
                    sum(len(remaining_fields)) as unresolved_breaches,
                    countif(cash_day) as cash_days, countif(not complete) as incomplete_days,
                    countif(unresolved_material) as material_case_days
                from pair_cases group by 1,2,3,4,5,6,7 order by 1,2,3,4,5,6,7
            """,
        }
        for name, sql in files.items():
            db.sql(sql).write_parquet(str(out / f"{name}.parquet"), compression="zstd")
    summary["input_sha256"] = hashes
    summary["output_sha256"] = {
        f"{name}.parquet": digest(out / f"{name}.parquet") for name in files
    }
    (out / "summary.json").write_text(
        json.dumps(summary, allow_nan=False, indent=2, sort_keys=True) + "\n"
    )
    return summary


def attrition_bounds(returns):
    """Equal origin weight. Missing observations are never written back as returns."""
    values = np.asarray(returns, dtype=float)
    if (
        values.ndim != 1
        or not values.size
        or np.isinf(values).any()
        or (values < -1).any()
    ):
        raise ValueError("expected simple returns or nulls")
    seen = values[~np.isnan(values)]
    n = len(values)
    k = n - len(seen)
    total = float(seen.sum())
    losses = int((seen < 0).sum())
    return {
        "n": n,
        "missing": k,
        "observed_mean": float(seen.mean()) if len(seen) else None,
        "fraction_losing_bounds": [losses / n, (losses + k) / n],
        "lower_mean_at_total_loss": (total - k) / n,
        "upper_mean": None if k else total / n,
        "missing_mean_for_zero": -total / k if k else None,
        "stressed_mean_by_assumed_missing_percent": {
            str(pct): (total + k * pct / 100) / n for pct in (-100, -50, -10, 0, 10)
        },
    }


def _reference(db, root, dest):
    """Retain a compact private extract of cross-ticker and exit-mark searches."""
    dest.mkdir()
    files = {
        "legacy": root / "priceslab/parsed/yahoo.parquet",
        "recent": root / "priceslab/stock_prices.parquet",
        "iex": root / "priceslab/parsed/iex.parquet",
        "marjanovic": root / "priceslab/parsed/marjanovic.parquet",
    }
    for name, path in files.items():
        db.execute(
            f"create temporary view src_{name}_gap as select * from read_parquet({quote(path)})"
        )
    # Search the full earlier archive by *volume and date*, never overwrite an
    # issue using the nearest price. Isolated coincidences are retained separately.
    db.sql("""
        with contacts as (
            select distinct q.security_id, q.ticker, y.ticker as other_ticker
            from reviewed q join comparisons c using(ticker,date)
            join src_legacy_gap y on y.date=c.date and y.volume=c.h_volume
            where q.unresolved_material and y.ticker<>c.ticker and y.volume>0
              and abs(c.h_close-y.close)<=0.01
        )
        select a.*,q.date,y.close as other_close,y.volume as other_volume
        from contacts a join reviewed q using(security_id,ticker)
        left join src_legacy_gap y on y.date=q.date and y.ticker=a.other_ticker
        order by a.security_id,a.other_ticker,q.date
    """).write_parquet(str(dest / "crosswalk.parquet"), compression="zstd")
    queries = []
    for name in files:
        key = "symbol" if name == "recent" else "ticker"
        day = "cast(p.report_date as date)" if name == "recent" else "p.date"
        queries.append(f"""
            select s.security_id, s.prior_session, '{name}' as archive,
                count(*) filter(where p.close>0 and isfinite(p.close)) as possible_marks
            from exit_cases s left join src_{name}_gap p
              on p.{key}=s.legacy_symbol and {day}=s.prior_session group by 1,2
        """)
    db.sql(" union all ".join(queries) + " order by 1,3").write_parquet(
        str(dest / "marks.parquet")
    )
    manifest = {
        "archives": {key: digest(path) for key, path in files.items()},
        "extracts": {
            n: digest(dest / n) for n in ("crosswalk.parquet", "marks.parquet")
        },
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


def _triage(db, out):
    db.execute("""
        create temp table cross_ticker as
        with issuers as (
            select instance_hint as ticker,min(cik) as cik from annual
            where form='10-K' and eligible_date and year(period) between 2013 and 2017
            group by 1 having count(distinct cik)=1
        ), grid as (
            select security_id,count(*) as days from reviewed group by 1
        ), matches as (
            select r.security_id,r.ticker,r.other_ticker, count(*) as observations,
                count(distinct r.date) as n_dates,
                countif(r.other_volume>0 and r.other_volume=c.h_volume
                        and abs(r.other_close-c.h_close)<=.01) as same_marks
            from reference_rows r join comparisons c using(ticker,date)
            group by 1,2,3
        )
        select m.*,i.cik,j.cik as other_cik,g.days
        from matches m join issuers i using(ticker)
        join issuers j on j.ticker=m.other_ticker join grid g using(security_id)
        where i.cik<>j.cik and same_marks=g.days and n_dates=g.days and observations=g.days
            and g.days>1 qualify count(*) over(partition by m.security_id)=1
    """)
    # Two-session endpoints can agree despite conflicting daily closes.
    # This diagnostic never substitutes a multi-day return for a bad daily one.
    db.execute("""
        create temp table material_cases as
        with aligned as (
            select q.security_id,q.date,c.r_i_close,c.r_y_close,c.price_bp,
                lead(c.r_i_close) over w next_i,lead(c.r_y_close) over w next_y,
                lead(c.price_bp) over w next_gap,lead(q.date) over w next_date
            from reviewed q join comparisons c using(ticker,date)
            window w as (partition by q.security_id order by q.date)
        ), observed as (
            select security_id,date,next_date,coalesce(price_bp>5 and next_gap>5 and
                abs((1+r_i_close)*(1+next_i)-(1+r_y_close)*(1+next_y))*10000<=5,false)
                as offset_pair_start from aligned
        ), endpoints as (
            select *,coalesce(lag(offset_pair_start) over(partition by security_id order by date),false)
                as offset_pair_end from observed
        ), pairs as (
            select q.*,c.s_split_factor,c.d_amount, c.iex_with_factor_bp,c.second_split_error_bp,
                c.r_i_close,c.r_y_close,c.prior_adjusted,c.r_m_close,c.r_y_adj_close,
                c.reinvested,x.other_ticker,x.cik,x.other_cik,
                o.offset_pair_start,o.offset_pair_end,o.next_date,
                coalesce(q.cash_day and not q.conflict and q.complete and q.reinvest_bp>5
                    and q.previous_bp<=5 and q.adjusted_bp<=5 and q.price_bp<=5 and q.split_basis_bp<=5
                    and abs(c.prior_adjusted-c.r_m_close)*10000<=5,false) as basis_sensitive
            from reviewed q join comparisons c using(ticker,date)
            left join cross_ticker x using(security_id,ticker)
            join endpoints o using(security_id,date) where q.unresolved_material
        )
        select *,case when other_ticker is not null then 'different_cik_full_spell_match'
            when collision or ambiguous_link then 'identity_collision'
            when factor_convention_hint then 'factor_aligns_iex_only'
            when factor_day or event_day then 'other_corporate_action'
            when basis_sensitive then 'cash_adjustment_convention'
            when cash_day or possible_dividend_shift then 'distribution_or_timing'
            when offset_pair_start or offset_pair_end then 'two_session_offset'
            when not complete then 'incomplete_source_evidence'
            when len(unresolved_fields)=1 and list_contains(unresolved_fields,'iex_vs_marjanovic_bp')
                then 'price_total_comparison_only'
            else 'other_return_conflict' end as investigation
        from pairs where unresolved_material
    """)
    count, unique, locked = db.execute("""
        select count(*),count(distinct(security_id,date)),
            countif(quarantine and not adjusted_day) from material_cases
    """).fetchone()
    if (
        count != unique
        or count != locked
        or count
        != db.sql("select countif(unresolved_material) from reviewed").fetchone()[0]
    ):
        raise ValueError("material records or quarantine changed")
    db.sql("select * from material_cases order by security_id,date").write_parquet(
        str(out / "material.parquet"), compression="zstd"
    )
    db.execute("""
        create temp table exits as
        select s.*,m.searches,m.possible_marks,
            case when s.kind='no_distribution' and try_cast(s.cash_usd as double)=0
                then -1.0 end as conditional_common_entitlement_loss
        from exit_cases s join (
            select security_id,prior_session,count(distinct archive) as searches,
                sum(possible_marks) as possible_marks from mark_search group by 1,2
        ) m using(security_id,prior_session)
    """)
    if (
        db.sql("select countif(searches=4) from exits").fetchone()[0]
        != db.sql("select count(*) from exit_cases").fetchone()[0]
    ):
        raise ValueError("missing settlement evidence")
    db.sql("select * from exits order by security_id").write_parquet(
        str(out / "terminals.parquet")
    )
    return {
        "material_days": count,
        "still_quarantined": locked,
        "corrected_returns": 0,
        "cases": _rows(
            db,
            """
            select investigation,count(*) as days,count(distinct security_id) as spells,
                countif(cash_day) as cash_days,countif(factor_day) as factor_days,
                countif(not complete) as incomplete
            from material_cases group by 1 order by 1
        """,
        ),
        "full_spell_conflicts": _rows(
            db,
            """
            select count(*) as spells,sum(days) as days,sum(same_marks) as matches from cross_ticker
        """,
        )[0],
        "exits": _rows(
            db,
            """
            select count(*) as old_issues,sum(searches) as archive_lookups,
                sum(possible_marks) as possible_marks,count(gross_exit_return) as labelled,
                count(conditional_common_entitlement_loss) as conditional_zero_entitlements
            from exits
        """,
        )[0],
    }


def _passive_path(block):
    """Post hoc ownership sensitivity only. Never upgrade the original label."""
    if (
        block.session_offset.tolist() != list(range(22))
        or not block.day.is_monotonic_increasing
        or not block.day.is_unique
        or not block.mark_status.eq("observed").all()
        or not block.quality_reason.isin(["matched", "expired_document"]).all()
        or not block.event_status.isin(["cash_record", "no_cash_record"]).all()
        or not block.price_gap_bp.between(0, LIMITS["price_bp"]).all()
        or not block.distribution_gap_bp.between(0, LIMITS["previous_bp"]).all()
        or not block.close.gt(0).all()
        or not np.isfinite(block.close).all()
    ):
        return None
    has_cash = block.event_status.eq("cash_record")
    if not block.cash[has_cash].gt(0).all() or not block.cash[~has_cash].isna().all():
        return None
    # The same ex-close reinvestment convention as the historical labels.
    history = block.assign(dividend=block.cash.where(has_cash, 0.0), split_ratio=1.0)
    wealth = total_wealth(history.set_index("day"), basis="split_adjusted")
    return float(wealth.iloc[-1] - 1)


def _origins(db):
    # A later filing cannot repair an earlier research input. Ask the different
    # question of how passive ownership alone might have fared across expiry.
    origins = db.sql("""
        with later as (
            select q.origin,count(*) as candidates, min(p.filing_13f) as later_accession,
                min(p.first_session) as later_date,
                bool_and(p.linked and p.cik=q.cik and p.cusip=q.cusip and p.ticker=q.ticker
                    and p.share_class=q.share_class and p.key=q.key and p.name=q.name
                    and p.quarter_end>=q.outcome_end and p.first_session>q.outcome_end
                    and p.disclosure_day>q.outcome_end) as consistent
            from quarters q join quarters p on p.candidate_id=q.candidate_id
                and p.quarter_end::date-q.quarter_end::date between 89 and 92
            where q.linked and q.prior_complete and not q.outcome_complete group by q.origin
        )
        select l.*, q.ticker,q.cusip,q.sic2,q.size_band,q.net_income,q.equity,q.cfo,q.fcf_proxy,
            q.prior_return,q.prior_activity,q.prior_volatility,q.prior_impact,
            q.manager_expires,q.filing_13f,q.missing_quotes,q.outcome_complete,
            q.ever_exit,q.ever_chapter11,q.linked,q.prior_complete,
            p.later_accession,p.later_date,
            coalesce(q.manager_expires<=q.outcome_end,false) as manager_expiry,
            coalesce(q.first_outcome_gap='expired_document' and q.manager_expires<=q.outcome_end
                and p.candidates=1 and p.consistent
                and (q.amended_after is null or q.amended_after>=q.outcome_end)
                and (q.changed_after is null or q.changed_after>=q.outcome_end)
                and (q.conflict_after is null or q.conflict_after>=q.outcome_end)
                and (q.other_cik_from is null or q.other_cik_from>q.outcome_end)
                and (q.transition_date is null or q.transition_date>q.outcome_end)
                and (q.adverse_effective is null or q.adverse_effective>q.outcome_end)
                and not q.ever_exit and not q.ever_chapter11
                and not exists(select 1 from cross_ticker x where x.ticker=q.ticker),
                false) as ownership_candidate
        from original_labels l join quarters q using(origin,cik,candidate_id,first_session,outcome_end)
        left join later p using(origin) order by l.origin
    """).df()
    if (
        len(origins) != db.sql("select count(*) from original_labels").fetchone()[0]
        or origins.origin.duplicated().any()
        or not (origins.linked & origins.prior_complete).all()
        or not origins.outcome_complete.eq(origins.reinvested_return.notna()).all()
        or not origins.archive_return.notna().eq(origins.outcome_complete).all()
    ):
        raise ValueError("formation or label key mismatch")
    db.register(
        "ownership_keys",
        origins[origins.ownership_candidate][
            [
                "origin",
                "candidate_id",
                "cik",
                "cusip",
                "ticker",
                "first_session",
                "outcome_end",
            ]
        ],
    )
    blocks = db.sql("""
        with sessions as (select day,row_number() over(order by day) as n from calendar)
        select d.*,p.close::double as close
        from ownership_keys k join paths d using(origin,candidate_id,cik,cusip,ticker,first_session)
        join sessions a on a.day=k.first_session
        join sessions b on b.day=d.day and b.n=a.n+d.session_offset
        join quote_slice p on p.symbol=k.ticker and p.report_date::date=d.day
        where d.session_offset between 0 and 21 and d.day<=k.outcome_end
        order by d.origin,d.session_offset
    """).df()
    db.unregister("ownership_keys")
    sensitivity = {
        origin: _passive_path(group) for origin, group in blocks.groupby("origin")
    }
    origins["ownership_sensitivity"] = origins.origin.map(sensitivity).astype(float)
    if (
        origins.ownership_sensitivity.notna() & origins.reinvested_return.notna()
    ).any():
        raise ValueError("overlapping outcomes")
    return origins


def _missingness(origins):
    missing = origins.reinvested_return.isna()
    sensitivity = origins.reinvested_return.combine_first(origins.ownership_sensitivity)
    comparison = {}
    for name in ["prior_return", "prior_activity", "prior_volatility", "prior_impact"]:
        x = origins[name]
        lost, retained = x[missing], x[~missing]
        scale = np.sqrt((lost.var() + retained.var()) / 2)
        comparison[name] = {
            "missing_mean": float(lost.mean()),
            "complete_mean": float(retained.mean()),
            "standardized_difference": float((lost.mean() - retained.mean()) / scale)
            if scale > 0
            else None,
        }

    def groups(values):
        rows = []
        for name, group in origins.groupby(values, dropna=False):
            ix = group.index
            rows.append(
                {
                    "group": str(name),
                    "n": len(ix),
                    "missing": int(missing[ix].sum()),
                    "attrition": float(missing[ix].mean()),
                    "sensitivity_only": int(group.ownership_sensitivity.count()),
                }
            )
        return rows

    anchors = origins.first_session.dt.strftime("%Y-%m-%d")
    blind = missing.groupby(anchors).transform("all")
    return {
        "primary": attrition_bounds(origins.reinvested_return),
        "excluding_wholly_missing_dates": attrition_bounds(
            origins.reinvested_return[~blind]
        ),
        "wholly_missing_dates": int(anchors[blind].nunique()),
        "wholly_missing_date_origins": int(blind.sum()),
        "eligible_known_chapter11_or_exit": int(
            (origins.ever_exit | origins.ever_chapter11).sum()
        ),
        "windows_with_missing_quote": int(origins.missing_quotes.gt(0).sum()),
        "first_failure": {
            str(k): int(v) for k, v in origins.first_outcome_gap.value_counts().items()
        },
        "by_anchor": groups(anchors),
        "by_size": groups(origins.size_band),
        "by_prior_return_sign": groups(origins.prior_return.lt(0)),
        "by_reported_loss": groups(
            origins.net_income.lt(0).where(origins.net_income.notna(), "unknown")
        ),
        "by_sic2": groups(origins.sic2),
        "observable_composition": comparison,
        "manager_expiry": int(origins.manager_expiry.sum()),
        "manager_expiry_first": int(
            (
                origins.manager_expiry
                & origins.first_outcome_gap.eq("expired_document")
            ).sum()
        ),
        "passive_dates": [
            {
                "first_session": date,
                "count": int(rows.ownership_sensitivity.count()),
                "mean": float(rows.ownership_sensitivity.mean()),
            }
            for date, rows in origins.groupby(anchors)
            if rows.ownership_sensitivity.count()
        ],
        "later_filing_candidates": int(origins.ownership_candidate.sum()),
        "passive_only": int(origins.ownership_sensitivity.count()),
        "passive_only_mean": float(origins.ownership_sensitivity.mean())
        if origins.ownership_sensitivity.count()
        else None,
        "including_passive_sensitivity": attrition_bounds(sensitivity),
    }


def review(root: Path, out: Path, *, evidence: Path | None = None) -> dict:
    """Review only the frozen exceptions. Set evidence to a compact reference folder."""
    out.mkdir(parents=True, exist_ok=False)
    paths = {
        "reviewed": root / "next/quality/daily.parquet",
        "quarters": root / "next/cohort/quarters.parquet",
        "paths": root / "next/cohort/daily.parquet",
        "original_labels": root / "next/catalog/labels.parquet",
        "quote_slice": root / "next/inputs/priceslab/stock_prices.parquet",
        "exit_cases": root / "follow/sealed/settlements.parquet",
    }
    database = root / "db/verified.duckdb"
    with duckdb.connect(str(database), read_only=True) as db:
        db.execute("set threads=2; set memory_limit='1350MB'")
        db.execute("set temp_directory=?", [str(out / "spill")])
        for name, path in paths.items():
            db.execute(
                f"create temporary view {name} as select * from read_parquet({quote(path)})"
            )
        if evidence is None:
            evidence = out / "reference"
            _reference(db, root, evidence)
        manifest = json.loads((evidence / "manifest.json").read_text())
        for name, file in [
            ("reference_rows", "crosswalk.parquet"),
            ("mark_search", "marks.parquet"),
        ]:
            checked(evidence / file, manifest["extracts"][file])
            db.execute(
                f"create temporary view {name} as select * from read_parquet({quote(evidence / file)})"
            )
        triage = _triage(db, out)
        origins = _origins(db)
    origins.to_parquet(out / "origins.parquet", index=False, compression="zstd")
    summary = {
        "action": "NO_ACTION",
        "independent": False,
        "triage": triage,
        "attrition": _missingness(origins),
        "input_sha256": {
            name: digest(p)
            for name, p in {
                **paths,
                "database": database,
                "reference": evidence / "manifest.json",
            }.items()
        },
        "scope": [
            "Index-spell anomalies and non-index candidate origins have distinct denominators.",
            "Alternate ticker matches require every session, positive equal volume, close within one cent and different SEC 10-K prefix CIKs. Never remap on this evidence alone.",
            "A two-session offset, factor or cash convention hint cannot validate daily returns.",
            "A zero common entitlement is conditional on owning a positive eligible mark and no other proceeds. No terminal return was inferred.",
            "Equal origin weights over 21 sessions, repeated firms and common dates. No independent sample or trading P&L.",
            "A total-loss floor assumes limited liability and no leverage. No finite upside cap. The tipping point solves for a zero pooled arithmetic mean.",
            "Ownership sensitivity uses a later same-class 13F link only after the fact, complete matched quotes and ex-close cash reinvestment after original manager expiry. It conditions on continued reporting and cannot establish ownership or replace missing labels.",
            "Observable composition differences do not identify the unobserved returns. Stress values are missing-group means only, never individual imputations.",
        ],
    }
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False, sort_keys=True) + "\n"
    )
    return summary


if __name__ == "__main__":
    if sys.argv[1] == "review":
        print(
            review(
                Path(sys.argv[2]),
                Path(sys.argv[3]),
                evidence=Path(sys.argv[4]) if len(sys.argv) > 4 else None,
            )["triage"]
        )
    else:
        print(run(*(Path(arg) for arg in sys.argv[1:]))["daily"])
