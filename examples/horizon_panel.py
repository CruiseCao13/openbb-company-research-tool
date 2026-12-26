"""Fixed pre-2020 roster and split-adjusted local observations for horizon_study."""
from hashlib import file_digest, sha256
import json
from pathlib import Path

import numpy as np
import pandas as pd

from examples.evaluate_archive import PIN, MARKET
from research.core.fundamentals import _source

ROSTER_SHA = "2572e9bf74be0da709f5b26207927e920e79ef6beab5d092937f37fb4315db82"
CUTOFF = "2020-01-01"
HORIZONS = (5, 21, 63, 126, 252)


def sources(root):
    manifest = json.loads(Path(__file__).with_name("sources.json").read_text())
    holdings = root / "holdings" / "2019-holdings.parquet"
    with holdings.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != ROSTER_SHA:
            raise ValueError("unrecognized 13F archive")
    paths = {"holdings": str(holdings)}
    for name in (*PIN, "stock_sec_filing"):
        paths[name] = _source(root, manifest, name, pins=PIN) if name in PIN else _source(root, manifest, name)
    return paths


def roster(db, paths):
    """Require a unique high-confidence key and a matching 2019 filing."""
    holdings = db.execute("""
        SELECT DISTINCT ticker, issuer_cik AS cik, cusip FROM read_parquet(?)
        WHERE period_of_report = '2019-09-30'
          AND accepted_at < TIMESTAMPTZ '2020-01-01 00:00:00+00'
          AND NOT knowledge_estimated AND match_confidence = 'high'
          AND put_call IS NULL AND shares_or_principal_type = 'SH'
          AND upper(trim(title_of_class)) IN
            ('COM','COMMON','COMMON STOCK','COM NEW','CL A','CL B','COM CL A',
             'COM CL B','COMMON SHARES','CLASS A','CLASS B')
          AND ticker IS NOT NULL AND regexp_full_match(issuer_cik, '[0-9]{10}')
          AND length(cusip) = 9 AND cusip <> '000000000' ORDER BY ticker, cik, cusip
        """, [paths["holdings"]]).df()
    unique = holdings.loc[~holdings.apply(lambda s: s.duplicated(keep=False)).any(axis=1)]
    # Map by prior filings only. A later collision halts observations from
    # disclosure onwards but never removes the name from an earlier roster.
    db.register("keys_2019", unique)
    try:
        links = db.execute("""
            WITH links AS (
                SELECT k.ticker, k.cik, f.cik AS mapped, f.form_type,
                       greatest(f.filing_date, left(f.acceptance_date_time, 10)) AS day
                FROM keys_2019 k JOIN read_parquet(?) f ON k.ticker = f.symbol
                WHERE try_cast(f.filing_date AS DATE) IS NOT NULL
            )
            SELECT ticker,
                bool_or(day < '2020-01-01' AND mapped = cik) AS linked,
                bool_or(day BETWEEN '2019-01-01' AND '2019-12-31'
                        AND mapped = cik AND form_type = '10-K') AS annual,
                min(day) FILTER (WHERE mapped = cik) AS first_link,
                min(day) FILTER (WHERE mapped IS DISTINCT FROM cik) AS conflict
            FROM links GROUP BY ticker
            """, [paths["stock_sec_filing"]]).df()
    finally:
        db.unregister("keys_2019")
    frame = unique[["ticker", "cik"]].merge(links, on="ticker", how="left", validate="1:1")
    ok = frame.linked.eq(True) & (frame.conflict.fillna("9999") >= CUTOFF)
    # Hash issuer identities, never returns, for a permanent out-of-issuer test.
    frame["test"] = frame.cik.map(lambda x: bool(sha256(x.encode()).digest()[0] & 1))
    frame["status"] = np.select([~ok, ~frame.annual.eq(True)],
                                ["unlinked_or_ambiguous", "no_2019_10k"], default="eligible")
    return frame, {"candidate_keys": len(holdings), "unique": len(unique),
                   "linked": int(ok.sum()), "eligible": int(frame.status.eq("eligible").sum())}


def suspicious_split(ratio, factor):
    """Is a >30% multiplicative price break closer to a raw split than continuity?"""
    jump = np.log(ratio)
    return (np.abs(jump) > np.log(1.30)) & (np.abs(jump + np.log(factor)) < np.abs(jump))


def tape(db, paths, tickers, days, exceptions, *, exclude_splits=False):
    """Return one log total-return series per column. Never bridge a bad mark."""
    shape = (len(days), len(tickers))
    close = np.full(shape, np.nan)
    cash = np.zeros(shape)
    bad = np.zeros(shape, bool)
    audit = {}
    lo, hi = min(tickers), max(tickers)
    for key, column in (("stock_prices", '"close"::DOUBLE AS price, volume'),
                        ("stock_dividend_events", "amount::DOUBLE AS cash"),
                        ("stock_split_events", "split_factor")):
        frame = db.execute(f"""
            SELECT symbol, report_date, {column} FROM read_parquet(?)
            WHERE symbol BETWEEN ? AND ? AND report_date BETWEEN ? AND ?
              AND symbol IN (SELECT unnest(?))
            """, [paths[key], lo, hi, days[0], days[-1], tickers.tolist()]).df()
        i = days.searchsorted(frame.report_date.to_numpy())
        j = tickers.get_indexer(frame.symbol)
        if (j < 0).any() or frame.duplicated(["symbol", "report_date"]).any():
            raise ValueError(f"duplicate or foreign key in {key}")
        ok = days.to_numpy()[i] == frame.report_date.to_numpy()
        if key == "stock_prices":
            ok &= (frame.price.gt(0) & np.isfinite(frame.price) & frame.volume.gt(0)).fillna(False).to_numpy(bool)
            close[i[ok], j[ok]] = frame.price.to_numpy()[ok]
        elif key == "stock_dividend_events":
            ok &= (frame.cash.gt(0) & np.isfinite(frame.cash)).fillna(False).to_numpy(bool)
            cash[i[ok], j[ok]] = frame.cash.to_numpy()[ok]
        else:
            ok &= frame.split_factor.str.fullmatch(r"[1-9][0-9]*:[1-9][0-9]*", na=False).to_numpy(bool)
            # This archive is supposed to be split-adjusted. Never repair a
            # suspected raw jump by multiplying an already adjusted path.
            ix = np.flatnonzero(ok & (i > 0))
            factor = frame.split_factor.iloc[ix].str.split(":").map(lambda pair: int(pair[0])/int(pair[1]))
            with np.errstate(invalid="ignore"):
                ratio = close[i[ix], j[ix]] / close[i[ix]-1, j[ix]]
                conflict = ix[suspicious_split(ratio, factor.to_numpy(float))]
            ok[conflict] = False
            if exclude_splits:
                ok[:] = False
            for k in conflict:
                exceptions.append((tickers[j[k]], days[i[k]], frame.split_factor.iloc[k],
                                   close[i[k]-1, j[k]], close[i[k], j[k]]))
        bad[i[~ok], j[~ok]] = True
        audit[key + "_quarantined"] = int((~ok).sum())
    # Detect possible relistings using quotes only, independently of the
    # event mask so a sensitivity exclusion cannot manufacture a suspension.
    anchor = days.searchsorted(CUTOFF)
    anchored = np.isfinite(close[anchor-1])
    gaps = (~np.isfinite(close[anchor:])).cumsum(axis=0, dtype=np.int32)
    gaps[21:] -= gaps[:-21].copy()
    blocked = np.where(gaps >= 21, np.arange(len(gaps))[:, None] + anchor, len(days))
    halted = np.where(anchored, blocked.min(axis=0), 0)
    close[bad] = np.nan
    ret = np.full(shape, np.nan)
    ret[1:] = np.log((close[1:] + cash[1:]) / close[:-1])
    return ret, audit, halted


def windows(logs, idx, cols, conflict):
    """Compute covariates before labels. An eligible origin can have no outcome."""
    present = np.isfinite(logs)
    missing = (~present).cumsum(axis=0, dtype=np.int32)
    values = np.where(present, logs, 0.)
    total = values.cumsum(axis=0)
    squares = np.square(values).cumsum(axis=0)
    ii, jj = np.nonzero((missing[idx] == missing[idx-126]) & (idx[:, None] < conflict))
    end = idx[ii]
    data = {"i": end, "ticker": cols.to_numpy()[jj]}
    for n in (5, 21, 126):
        delta = total[end, jj] - total[end-n, jj]
        data[f"r{n}"] = delta
        if n != 5:
            ss = squares[end, jj] - squares[end-n, jj]
            data[f"v{n}"] = np.sqrt(np.maximum(ss - delta**2/n, 0.) / (n-1))
    start = end + 1
    for h in HORIZONS:
        stop = start + h
        ok = (stop < len(logs)) & (stop < conflict[jj])
        k = np.where(ok)[0]
        valid = k[missing[stop[k], jj[k]] == missing[start[k], jj[k]]]
        y = np.full(len(jj), np.nan)
        y[valid] = np.expm1(total[stop[valid], jj[valid]] - total[start[valid], jj[valid]])
        data[f"y{h}"] = y.round(12)
    return pd.DataFrame(data)


def extract(root, out, *, exclude_splits=False):
    import duckdb
    import exchange_calendars as xc

    if xc.__version__ != "4.11.1":
        raise ValueError("calendar version")
    days = pd.Index(xc.get_calendar("XNYS", start="1999-01-22", end="2026-12-18")
                    .sessions.strftime("%Y-%m-%d"))
    if len(days) != 7021:
        raise ValueError("session drift")
    grid = np.arange(len(days))
    anchor = days.searchsorted(CUTOFF)
    idx = grid[(grid >= 126) & ((grid-anchor) % 21 == 0)]
    paths = sources(root)
    parts, exceptions = [], []
    with duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}) as db:
        names, audit = roster(db, paths)
        names["anchor_quote"] = pd.array([None]*len(names), dtype="Int64")
        names = names.set_index("ticker", drop=False)
        roles = names[names.status == "eligible"].set_index("ticker").sort_index()
        if MARKET in roles.index:
            raise ValueError("benchmark in roster")
        syms = pd.Index([MARKET])
        spy, market_audit, _ = tape(db, paths, syms, days, exceptions)
        if not np.isfinite(spy[1:]).all():
            raise ValueError("incomplete SPY calendar")
        check = json.loads(Path(__file__).with_name("study.json").read_text())
        def verify(symbol, logs):
            left, right = days.get_loc("2024-12-31"), days.get_loc("2025-12-31")
            annual = np.expm1(logs[left+1:right+1].sum())
            if not abs(annual - check[symbol]["checks"]["total_return"]["value"]) < 1e-12:
                raise ValueError("2025 study mismatch")
        verify(MARKET, spy[:, 0])
        market = windows(spy, idx, syms, np.array([len(days)]))
        audit.update(market=market_audit, signal_grid=len(idx),
                     test_roster=int(roles.test.sum()), train_roster=int((~roles.test).sum()))
        for begin in range(0, len(roles), 160):
            batch = roles.iloc[begin:begin+160]
            logs, counts, halted = tape(db, paths, batch.index, days, exceptions,
                                        exclude_splits=exclude_splits)
            names.loc[batch.index, "anchor_quote"] = (halted > 0).astype(int)
            audit["missing_anchor"] = audit.get("missing_anchor", 0) + int((halted == 0).sum())
            audit["extended_gap"] = audit.get("extended_gap", 0) + int(((halted > 0) & (halted < len(days))).sum())
            for key, count in counts.items():
                audit[key] = audit.get(key, 0) + count
            if "AAPL" in batch.index:
                verify("AAPL", logs[:, batch.index.get_loc("AAPL")])
            # Freeze on the first session after a conflicting identifier is public.
            stop = days.searchsorted(batch.conflict.fillna("9999").to_numpy(), side="right")
            part = windows(logs, idx, batch.index, np.minimum(stop, halted))
            first = pd.Series(days.searchsorted(batch.first_link.to_numpy(), side="right"), index=batch.index)
            part = part.loc[part.i - 126 >= part.ticker.map(first)].copy()
            part["test"] = part.ticker.map(batch.test)
            # Exclude pre-test history of the held-out issuers even from preprocessing.
            parts.append(part[~part.test | (part.i >= anchor)])
    names.to_csv(out/"roster.csv", index=False)
    panel = pd.concat(parts, ignore_index=True).sort_values(["i", "ticker"]).reset_index(drop=True)
    audit["split_conflicts"] = len(exceptions)
    pd.DataFrame(exceptions, columns=["ticker", "day", "factor", "before", "after"]).to_csv(
        out/"split_review.csv", index=False)
    return days, market, panel, audit
