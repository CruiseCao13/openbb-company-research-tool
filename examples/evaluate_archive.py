"""Offline walk-forward reconstruction, OpenBB Company Research Tool.

Use the monitor extras. Set OPENBB_ARCHIVE to the directory containing
yahoo-finance-data. Pass --out pointing to a new directory outside the repo.
By default the three Parquet files are checked against examples/sources.json
and the 2025 AAPL/SPY result against its sibling study.json.
No archive repair, network access or point-in-time claims. Uses PR #16's
unshifted model and a paired 18-block comparison cohort on the PR #15 data.
"""
from argparse import ArgumentParser
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import date
from hashlib import file_digest, sha256
import json
from math import fsum, isfinite, prod
import os
from pathlib import Path
import sys

import duckdb
import exchange_calendars as xc

from research.core.evaluation import compare_models, expanding_reference


EQUITIES = ("AAPL", "MSFT", "NVDA", "JPM", "JNJ", "CAT", "KO", "CVX", "WHR")
MARKET = "SPY"
PIN = {
    "stock_prices": "7354781d57f4762a8cbcb0a2efa3a417e1470b3c5eee489276610e3db6997875",
    "stock_dividend_events": "fe797ba29b0cd4cb04de97e454522016de1414d0ad7e9944eade8bc41d8312b9",
    "stock_split_events": "b94ba18ff77eaf05fee0bdecb402ca9dfafa82f3c2fd546c3f54fce1d7897ff1",
}
H = 21
LOOKBACK = 18 * H
THRESHOLDS = (-0.10, 0.0, 0.10)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def posterior(returns):
    counts = Counter(bisect_right(THRESHOLDS, r) for r in returns)
    return [(counts[j] + 0.5) / (len(returns) + 2) for j in range(4)]


def load_archive(root, sessions, manifest_path):
    """Validate each immutable local file before querying it. Never fill holes."""
    symbols = (*EQUITIES, MARKET)
    data = {s: {} for s in symbols}
    manifest = json.loads(manifest_path.read_text())
    with duckdb.connect(":memory:", config={"threads": 2}) as db:
        for key, fields in (("stock_prices", '"close", volume'),
                            ("stock_dividend_events", "amount"),
                            ("stock_split_events", "split_factor")):
            entry = manifest[key]
            check(entry["path"] == f"yahoo-finance-data/{key}.parquet", key)
            path = root / entry["path"]
            check(entry["sha256"] == PIN[key] and path.stat().st_size == entry["bytes"], key)
            with path.open("rb") as source:
                check(file_digest(source, "sha256").hexdigest() == PIN[key], key)
            for s in symbols:
                data[s][key] = {}
            query = f"""SELECT symbol, report_date, {fields} FROM read_parquet(?)
                        WHERE symbol IN (SELECT unnest(?))
                        AND report_date BETWEEN ? AND ? ORDER BY symbol, report_date"""
            for s, day, *values in db.execute(query, [str(path), list(symbols), sessions[0], sessions[-1]]).fetchall():
                check(day == date.fromisoformat(day).isoformat(), "Invalid date")
                check(day not in data[s][key], f"Duplicate {key} {s} {day}")
                data[s][key][day] = values
    return data


def intervals(symbol, records, sessions, evidence):
    prices = records["stock_prices"]
    dividends = records["stock_dividend_events"]
    splits = records["stock_split_events"]
    # A single shared schedule is required, including all interior closes.
    check(list(prices) == sessions, f"Session mismatch for {symbol}")
    for p, volume in prices.values():
        check(p is not None and isfinite(p) and p > 0 and volume and volume > 0, symbol)
    invalid = []
    for events, kind in ((dividends, "dividend"), (splits, "split")):
        for day, (value,) in events.items():
            if day not in prices:
                invalid.append([day, f"off_session_{kind}"])
            elif kind == "dividend" and (value is None or not isfinite(value) or value <= 0):
                invalid.append([day, "unusable_dividend"])
            elif kind == "split":
                x, y = map(int, value.split(":"))
                check(min(x, y) > 0, f"Malformed split {symbol} {day}")
    # An off-calendar event taints the crossing interval and the following
    # close itself. No event is shifted, imputed or applied a second time.
    bad = {bisect_left(sessions, d) for d, _ in invalid}
    factors = [None]
    for i in range(1, len(sessions)):
        if i in bad or i - 1 in bad:
            factors.append(None)
            continue
        day = sessions[i]
        prev = prices[sessions[i - 1]][0]
        close = prices[day][0]
        cash = dividends[day][0] if day in dividends else 0
        factors.append(float((close + cash) / prev))
    evidence[symbol] = dict(prices=len(prices), dividend_events=len(dividends),
                            split_events=len(splits), quarantined=invalid)
    results = [None] * H
    for i in range(H, len(sessions)):
        segment = factors[i-H+1:i+1]
        if None in segment:
            results.append(None)
            continue
        # Verify the gross-factor method against share accounting using
        # the supplied split-adjusted close and matching dividend basis.
        shares = 1.0
        for d in sessions[i-H+1:i+1]:
            if d in dividends:
                shares *= 1.0 + float(dividends[d][0] / prices[d][0])
        gross = prod(segment)
        alternate = shares * float(prices[sessions[i]][0] / prices[sessions[i-H]][0])
        check(abs(gross - alternate) < 1e-12, "Share ledger disagreement")
        check(bisect_right(THRESHOLDS, round(gross - 1, 12)) ==
              bisect_right(THRESHOLDS, round(alternate - 1, 12)), "Band disagreement")
        results.append(round(gross - 1, 12))
    return results, bad, factors


def predictions(i, historical, benchmark):
    # Histories are passed with no element dated later than i, and no
    # future corporate-action mask is an input to the predictive rule.
    check(len(historical) == len(benchmark) == i + 1, "Forecast cutoff")
    history18 = historical[i:i-LOOKBACK:-H]
    market6 = benchmark[i:i-6*H:-H]
    check(len(history18) == 18 and len(market6) == 6, "Incomplete windows")
    if None in history18 or None in market6:
        return None
    return posterior(history18[:6]), dict(uniform=[0.25]*4, history18=posterior(history18),
                                         market=posterior(market6))


def peers18(target, prior_estimates):
    """No outcome checks here. Each available peer has equal weight."""
    peers = [prior_estimates[s] for s in EQUITIES if s != target and s in prior_estimates]
    if len(peers) < 3:
        return None
    return [fsum(band) / len(peers) for band in zip(*peers, strict=True)]


def diagnostics(rows):
    rows = expanding_reference(rows)
    counts = Counter(x["origin"] for x in rows)
    complete = [x for x in rows if counts[x["origin"]] == len(EQUITIES)]
    return {
        "mode": "RETROSPECTIVE_ONLY",
        "all": compare_models(rows, with_history=False),
        "complete_dates": compare_models(complete, with_history=False),
        "recent_2020_onwards": compare_models([x for x in rows if x["origin"] >= "2020-01-01"], with_history=False),
        "issuers": {t: compare_models([x for x in rows if x["ticker"] == t], with_history=False) for t in EQUITIES},
    }


def reconstruct(root, manifest_path):
    """Share the exact price audit, historical sample and outcome clock."""
    check(xc.__version__ == "4.11.1", "Unexpected calendar version")
    check(posterior([-.11, -.1, 0, .1, 0, 0]) == [1.5/8, 1.5/8, 3.5/8, 1.5/8],
          "Band edges")
    cal = xc.get_calendar("XNYS", start="1999-01-22", end="2026-12-18")
    days = list(cal.sessions.strftime("%Y-%m-%d"))
    check(len(days) == 7021, "Calendar mismatch")
    source = load_archive(root, days, manifest_path)
    pinned_study = json.loads(manifest_path.with_name("study.json").read_text())
    quality = {}
    series, daily = {}, {}
    for symbol, records in source.items():
        history, bad, factors = intervals(symbol, records, days, quality)
        daily[symbol] = factors
        series[symbol] = (history, bad)
        if symbol in ("AAPL", MARKET):
            left, right = days.index("2024-12-31"), days.index("2025-12-31")
            actual = prod(factors[left+1:right+1]) - 1
            recorded = pinned_study[symbol]["checks"]["total_return"]["value"]
            check(abs(actual - recorded) < 1e-12 and right - left == 250, "Study mismatch")
            quality[symbol]["tie_to_2025_study"] = True
    rows = []
    benchmark = series[MARKET][0]
    totals = {sym: Counter() for sym in EQUITIES}
    peer_sizes = Counter()
    for i in range(LOOKBACK, len(days) - H - 1):
        # Compute every asset's estimate before checking *any* outcome.
        forecasts = {sym: predictions(i, series[sym][0][:i+1], benchmark[:i+1])
                     for sym in EQUITIES}
        priors = {s: f[1]["history18"] for s, f in forecasts.items() if f is not None}
        for sym, pred in forecasts.items():
            history, bad = series[sym]
            counts = totals[sym]
            counts["candidate"] += 1
            if pred is None:
                counts["history_excluded"] += 1
                continue
            probs, refs = pred
            peers = peers18(sym, priors)
            if peers is not None:
                refs["peers18"] = peers
            start, end = i+1, i+1+H
            if history[end] is None or start in bad:
                counts["outcome_excluded"] += 1
                continue
            check(all(not i-LOOKBACK <= d <= end for d in bad), "Window crosses bad event")
            peer_sizes[len(priors) - 1] += 1
            rows.append(dict(origin=days[i], start=days[start], end=days[end], ticker=sym,
                             probabilities=probs, realized_return=history[end], references=refs))
            counts["retained"] += 1
    for sym, counts in totals.items():
        quality[sym]["origins"] = dict(counts)
    rows.sort(key=lambda item: (item["origin"], item["ticker"]))
    encoded = json.dumps(rows, separators=(",", ":"), allow_nan=False).encode()
    info = dict(
        mode="Retrospective reconstruction only, no timestamped predictions",
        model_commit="31358023ba38b27286620f486d02e50d7bdb4b2d", archive_manifest="d7ea53f",
        source_sha256=PIN, rows_sha256=sha256(encoded).hexdigest(),
        environment=dict(python=sys.version.split()[0], duckdb=duckdb.__version__,
                         exchange_calendars=xc.__version__),
        sessions=dict(start=days[0], end=days[-1], count=len(days), calendar="XNYS"),
        first_origin=rows[0]["origin"], last_origin=rows[-1]["origin"],
        last_end=rows[-1]["end"], rows=len(rows), quality=quality,
        eligible_peer_counts=dict(peer_sizes),
        notes=[
            "Common price range begins on the latest first available session across the ten tickers.",
            "Inputs are one later snapshot with split-adjusted closes. Cash dividends are reinvested at ex-date close. No split multiplication. Gross USD, no fees, FX or taxes.",
            "Check price, dividend and split hashes. Reject duplicate dates and calendar gaps. Quarantine off-calendar events and non-positive recorded payouts. No imputation.",
            "The six blocks and SPY use 127 closes through origin. The 18-block history reference uses 379 closes. Eligibility requires all three inputs. SPY is not a target.",
            "peers18 equally averages available contemporaneous 18-block equity estimates, excluding the target and SPY. At least three peers are required. Peer outcomes never enter eligibility.",
            "The outcome path uses the next close to the close another 21 sessions later. Its availability affects only scoring eligibility.",
            "Selected surviving symbols, a retrospective archive and incomplete historical company identifiers preclude a point-in-time or population interpretation.",
            "Dividends may be rounded or missing. No independent event or historical adjustment certification. AAPL and SPY 2025 match the pinned study, which uses the same capture.",
            "Overlapping daily origins and common shocks imply dependence. Nonuniform coverage can reverse pooled versus within-issuer comparisons. Report matched dates and by-issuer results."
        ])
    return rows, info, source, days, daily


def main():
    os.umask(0o077)
    args = ArgumentParser(description=__doc__)
    args.add_argument("--manifest", type=Path, default=Path(__file__).with_name("sources.json"))
    args.add_argument("--out", required=True, type=Path, help="New private output directory")
    options = args.parse_args()
    if not os.environ.get("OPENBB_ARCHIVE"):
        args.error("Set OPENBB_ARCHIVE to the local parent of yahoo-finance-data")
    root = Path(os.environ["OPENBB_ARCHIVE"]).expanduser().resolve(strict=True)
    out = options.out.expanduser().resolve()
    if out.exists() or out.is_relative_to(root) or any((p / ".git").exists() for p in out.parents):
        args.error("--out must be new, outside Git and outside OPENBB_ARCHIVE")
    rows, info, _, _, _ = reconstruct(root, options.manifest)
    encoded = json.dumps(rows, separators=(",", ":"), allow_nan=False).encode()
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    (out / "rows.json").write_bytes(encoded)
    (out / "audit.json").write_text(json.dumps(info, indent=2)+"\n")
    scores = diagnostics(rows)
    (out / "scores.json").write_text(json.dumps(scores, indent=2, allow_nan=False)+"\n")
    print(info["rows"], info["first_origin"], info["last_origin"], info["last_end"])
    print({s: info["quality"][s]["origins"] for s in EQUITIES})


if __name__ == "__main__":
    main()
