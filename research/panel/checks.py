"""Historical constituent daily diagnostics only. No upstream independence claim.

Run with RAW PARSED SPANS NEW_OUT. Keep the parquet private. All prices use
published units. Unchanged ticker strings are candidate links, not verified IDs.
"""

import hashlib
import json
from pathlib import Path
import sys
import duckdb
import exchange_calendars as xc
import pandas as pd


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def grid(db, spans):
    sessions = xc.get_calendar(
        "XNYS", start="2012-12-01", end="2018-01-05"
    ).sessions_in_range("2013-01-01", "2017-12-31")
    db.register("calendar_days", pd.DataFrame({"day": sessions.date}))
    db.read_csv(str(spans), header=True).create_view("members")
    db.execute("""create temp table panel as select distinct day as date,ticker,start_date
      from members join calendar_days on day>=start_date and (end_date is null or day<end_date)
      where ticker not in ('AAPL','MSFT','NVDA')""")
    if db.sql("select count(*)-count(distinct (ticker,date)) from panel").fetchone()[0]:
        raise ValueError("overlapping membership spells")


def attach(db, raw, parsed):
    sources = {
        "iex": "i",
        "marjanovic": "m",
        "yahoo": "y",
        "stock_prices": "h",
        "stock_split_events": "s",
        "stock_dividend_events": "d",
    }
    for name, alias in sources.items():
        old = alias in ("i", "m", "y")
        db.read_parquet(
            str((parsed if old else raw) / (name + ".parquet"))
        ).create_view("raw_" + alias)
        if old:
            head = "ticker,date"
            fields = {
                "i": "open,high,low,close,volume",
                "y": "open,high,low,close,volume,adj_close",
                "m": "close",
            }[alias]
        else:
            head = "symbol as ticker,cast(report_date as date) as date"
            fields = {"d": "amount", "s": "split_factor", "h": "close,volume"}[alias]
        projections = ", ".join(
            f"{k} as {alias}_{k}"
            if k == "split_factor"
            else f"{k}::double as {alias}_{k}"
            for k in fields.split(",")
        )
        date = "date" if old else "report_date"
        ticker = "ticker" if old else "symbol"
        db.execute(f"""create temp table {alias} as select {head}, {projections}
        from raw_{alias}
        where {date} between '2013-01-01' and '2017-12-31' and {ticker} in (select ticker from panel)""")
    for alias in sources.values():
        if db.sql(
            f"select count(*)-count(distinct(ticker,date)) from {alias}"
        ).fetchone()[0]:
            raise ValueError("duplicate day for " + alias)
    db.execute("""create temp table joined as select * from panel
      left join i using (ticker,date) left join y using (ticker,date)
      left join m using (ticker,date) left join h using (ticker,date)
      left join d using (ticker,date) left join s using (ticker,date)""")


def differences(db):
    names = ["i_close", "m_close", "y_close", "y_adj_close", "h_close"]
    lags = ",".join(f"lag({n}) over w prev_{n}" for n in names)
    changes = ",".join(
        f"case when {n}>0 and prev_{n}>0 then {n}/prev_{n}-1 end as r_{n}"
        for n in names
    )
    return db.sql(f"""with lagged as (select *,{lags} from joined
       window w as (partition by ticker,start_date order by date)),
       returns as (select *,{changes},
       case when h_close>0 and prev_h_close>0 and coalesce(d_amount,0)>=0
          then (h_close+coalesce(d_amount,0))/prev_h_close-1 end as reinvested,
       case when h_close>0 and prev_h_close>coalesce(d_amount,0) and coalesce(d_amount,0)>=0
          then h_close/(prev_h_close-coalesce(d_amount,0))-1 end as prior_adjusted,
       try_cast(split_part(s_split_factor,':',1) as double)/
       nullif(try_cast(split_part(s_split_factor,':',2) as double),0) as split_ratio
       from lagged)
       select *,
       case when least(i_open,i_high,i_low,i_close,y_open,y_high,y_low,y_close)>0
            and i_open+i_high+i_low+i_close+y_open+y_high+y_low+y_close is not null
            then greatest(abs(i_open-y_open),abs(i_high-y_high),abs(i_low-y_low),abs(i_close-y_close)) end as ohlc_usd,
       case when i_close>0 and y_close>0 then abs(i_close-y_close) end as close_usd,
       case when i_volume>0 and y_volume>0 then abs(i_volume/y_volume-1) end as volume_rel,
       abs(r_i_close-r_y_close)*1e4 as price_bp,
       abs(r_i_close-r_m_close)*1e4 as iex_vs_marjanovic_bp,
       abs(r_m_close-r_y_adj_close)*1e4 as adjusted_bp,
       abs(reinvested-r_y_adj_close)*1e4 as reinvest_bp,
       abs(prior_adjusted-r_y_adj_close)*1e4 as previous_bp,
       case when split_ratio>0 then abs((1+r_h_close)*split_ratio-1-r_y_close)*1e4 end as second_split_error_bp,
       case when split_ratio>0 then abs((1+r_i_close)*split_ratio-1-r_y_close)*1e4 end as iex_with_factor_bp,
       abs(r_h_close-r_y_close)*1e4 as split_basis_bp
       from returns""")


def stats(db, col, limit, where="true"):
    n, passed, median, p95 = (
        db.sql(f"""select count({col}),count(*) filter(where {col}<={limit}),
       median({col}),quantile_cont({col},.95) from audit where {where}""").fetchone()
    )
    return dict(
        available=n,
        within=passed,
        outside=n - passed,
        tolerance=limit,
        median=median,
        p95=p95,
    )


def run(raw, parsed, spans, out):
    out.mkdir(parents=True, exist_ok=False)
    paths = (
        [spans]
        + [
            raw / (k + ".parquet")
            for k in ("stock_prices", "stock_dividend_events", "stock_split_events")
        ]
        + [parsed / (k + ".parquet") for k in ("iex", "marjanovic", "yahoo")]
    )
    result = dict(
        inputs={p.name: digest(p) for p in paths},
        upstream_independence=False,
        action="NO_ACTION",
        identity="ticker and spell only",
        session_model="XNYS",
        years=[2013, 2017],
        warnings=[
            "Different adjustment vintages and pricing conventions",
            "Yahoo mirrors share one vendor",
            "Event absence is not confirmation of zero",
            "No raw unadjusted split tape",
            "Only within-membership consecutive session returns",
        ],
    )
    result["mapping"] = {
        "sources": "i bundled IEX script, y Yahoo via Jacksoncrow, m Marjanovic unspecified producer, h Yahoo via defeatbeta. Same Yahoo vendor for split/dividend events.",
        "ohlc_usd": "Max absolute same-field difference i vs y, no currency conversion or scale correction.",
        "close_usd": "Absolute close difference i vs y.",
        "volume_rel": "Absolute i/y volume ratio minus one in magnitude, requiring positive volumes.",
        "price_bp": "i vs y daily close returns, absolute difference in basis points.",
        "iex_vs_marjanovic_bp": "i close return vs m adjusted return. Different conventions expected.",
        "adjusted_bp": "m adjusted vs y adjusted.",
        "reinvest_bp": "(h close + dividend) / prior h close vs y Adj Close ratio.",
        "previous_bp": "h close / (prior h close - dividend) vs y Adj Close ratio.",
        "split_basis_bp": "h vs y close returns at vendor event dates.",
        "second_split_error_bp": "Counterfactual double-adjustment of h using vendor ratio, vs y close.",
        "iex_with_factor_bp": "Diagnostic i gross close return times factor, vs y gross close return. Factors include non-standard events. No automatic restatement.",
        "tolerance": "Diagnostic thresholds only. Never certify or splice vendors from these differences.",
    }
    with duckdb.connect(
        config={
            "threads": 2,
            "memory_limit": "850MB",
            "temp_directory": str(out / "spill"),
        }
    ) as db:
        grid(db, spans)
        attach(db, raw, parsed)
        p = out / "daily.parquet"
        differences(db).write_parquet(str(p), compression="zstd")
        db.read_parquet(str(p)).create_view("audit")
        result["coverage"] = dict(
            zip(
                [
                    "sessions",
                    "tickers",
                    "expected_rows",
                    "iex",
                    "yahoo",
                    "marjanovic",
                    "hf_yahoo",
                    "splits",
                    "dividends",
                ],
                db.sql(
                    "select count(distinct date),count(distinct ticker),count(*),count(i_close),count(y_close),count(m_close),count(h_close),count(s_split_factor),count(d_amount) from audit"
                ).fetchone(),
            )
        )
        result["checks"] = {
            k: stats(db, k, t)
            for k, t in dict(
                ohlc_usd=0.01,
                close_usd=0.01,
                volume_rel=0.001,
                price_bp=5,
                iex_vs_marjanovic_bp=5,
                adjusted_bp=5,
                reinvest_bp=5,
                previous_bp=5,
            ).items()
        }
        result["split_dates"] = {
            k: stats(db, k, 5, "s_split_factor is not null")
            for k in ("split_basis_bp", "price_bp", "second_split_error_bp")
        }
        result["split_factor_categories"] = {}
        for label, expr in [
            (
                "whole_or_reciprocal",
                "(split_ratio=round(split_ratio) or 1/split_ratio=round(1/split_ratio))",
            ),
            (
                "other",
                "not (split_ratio=round(split_ratio) or 1/split_ratio=round(1/split_ratio))",
            ),
        ]:
            result["split_factor_categories"][label] = {
                k: stats(db, k, 5, "split_ratio>0 and " + expr)
                for k in ("price_bp", "iex_with_factor_bp")
            }
        result["dividend_dates"] = {
            k: stats(db, k, 5, "d_amount>0")
            for k in ("reinvest_bp", "previous_bp", "adjusted_bp")
        }
    (out / "audit.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
