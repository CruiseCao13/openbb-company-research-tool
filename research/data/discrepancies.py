"""Classify frozen quote disagreements without changing quotes or historical studies.

Use python -m research.data.discrepancies DATABASE QUALITY_DIRECTORY NEW_DIRECTORY.
All parquet outputs are private. Summary counts describe retrospective coverage.
No conversion of a coverage flag into an independent check or a trading input.
"""

import json
import sys
from pathlib import Path

import duckdb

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
        coverage[label] = _rows(db, f"""
            select countif({" or ".join(observed)}) as any_observed,
                countif({" and ".join(observed)}) as all_observed,
                countif(cash_day and ({" and ".join(observed)})) as cash_all_observed
            from decisions
        """)[0]
        projections.append(f"""
            select security_id,ticker,date,vintage,reason,legacy_reason,severity,resolution,
                cash_day, complete, unresolved_material, '{label}' as provider_pair,
                list_filter(failed, x -> x in ({metrics})) as pair_fields,
                list_filter(unresolved_fields, x -> x in ({metrics})) as remaining_fields
            from decisions where disputed
        """)
    db.execute("""
        create temporary table pair_cases as select * from (
        """ + " union all ".join(projections) + """
        ) p where len(pair_fields)>0
    """)
    return coverage


def _rows(db, sql):
    result = db.execute(sql)
    columns = [c[0] for c in result.description]
    return [dict(zip(columns, values, strict=True)) for values in result.fetchall()]


def _report(db):
    coverage = _pairs(db)
    by_pair = _rows(db, """
        select provider_pair, count(*) as disputed_pair_days, sum(len(pair_fields)) as breaches,
            countif(len(remaining_fields)=0) as aligned_pair_days,
            countif(len(remaining_fields)>0) as unresolved_pair_days,
            sum(len(remaining_fields)) as unresolved_breaches,
            countif(cash_day) as disputed_cash_days
        from pair_cases group by 1 order by 1
    """)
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
        summaries[key] = _rows(db, f"""
            select {key},count(*) as disputed_days,count(distinct security_id) as spells,
                countif(cash_day) as cash_days,countif(adjusted_day) as explained_days,
                countif(unresolved) as unresolved_days,countif(unresolved_material) as material_days
            from decisions where disputed group by 1 order by 1
        """)
    return {
        "daily": _rows(db, f"select {day_counts} from decisions")[0],
        "daily_by_cash": _rows(db, f"""
            select cash_day,{day_counts} from decisions group by 1 order by 1
        """),
        "monthly": _rows(db, f"select {month_counts} from months")[0],
        "monthly_by_cash": _rows(db, f"""
            select cash_days>0 as cash_month,{month_counts} from months group by 1 order by 1
        """),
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
        for name, path in zip(("frozen_days", "frozen_months"), inputs[1:], strict=True):
            db.execute(f"create temporary view {name} as select * from read_parquet({quote(path)})")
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


if __name__ == "__main__":
    print(run(*(Path(arg) for arg in sys.argv[1:]))["daily"])
