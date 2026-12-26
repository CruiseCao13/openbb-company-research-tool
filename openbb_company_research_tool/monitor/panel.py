"""Manual chart capture and offline multi-issuer probability reports."""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
from datetime import date, timedelta
from urllib.error import HTTPError
from urllib.parse import urlencode

import exchange_calendars as xc
import pandas as pd

from research.core.probabilities import HORIZON, VERSION, WINDOWS, blocks, distribution, joint, score_loss
from .store import fingerprint, now

LIMIT = 12_000_000
LAGS = (0, 1, 2)


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _unique(pairs):
    obj = dict(pairs)
    _require(len(pairs) == len(obj), "duplicate_json_key")
    return obj


def _read(path, maximum):
    _require(path.is_file() and not path.is_symlink(), "missing_or_linked_input")
    with path.open("rb") as f:
        raw = f.read(maximum + 1)
    _require(len(raw) <= maximum, "oversized_input")
    return raw


def _universe(cfg):
    names = cfg["companies"]
    _require(2 <= len(names) <= 100 and cfg["benchmark"] in names, "invalid_universe")
    _require(all(re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", t) and
                 re.fullmatch(r"[0-9]{10}", v["cik"]) for t, v in names.items()), "invalid_identifier")
    _require(len({v["cik"] for v in names.values()}) == len(names), "duplicate_issuer")
    return {"benchmark": cfg["benchmark"], "companies": names}


def _url(ticker, span):
    query = urlencode(dict(range=span, interval="1d", events="div,splits"))
    return f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?{query}"


def _grid(signal):
    d = date.fromisoformat(signal)
    cal = xc.get_calendar("XNYS", start=d-timedelta(days=740), end=d+timedelta(days=90))
    s = cal.schedule
    _require(d.isoformat() == signal and pd.Timestamp(d) in s.index, "not_a_session")
    pos = s.index.get_loc(pd.Timestamp(d))
    return s.iloc[pos-max(WINDOWS)*HORIZON-max(LAGS):pos+HORIZON+2]


def _stamp(value):
    t = pd.Timestamp(value)
    _require(not pd.isna(t) and t.tzinfo is not None and t.utcoffset().total_seconds() == 0,
             "expected_utc_timestamp")
    return t


def _clock(grid, started, finished):
    _require(grid.close.iloc[-HORIZON-2] + pd.Timedelta(minutes=30) <= started <= finished
             < grid.open.iloc[-HORIZON-1] and finished <= _stamp(now()), "outside_capture_window")


def _save(path, obj):
    with path.open("x", encoding="utf-8") as out:
        json.dump(obj, out, sort_keys=True, allow_nan=False)
        out.write("\n")


def capture(folder, cfg, signal):
    """One explicit pass. Preserve failures, never merge snapshots or retry."""
    from .feeds import fetch

    universe = _universe(cfg)
    grid = _grid(signal)
    moment = _stamp(now())
    _clock(grid, moment, moment)
    folder.mkdir(mode=0o700, parents=False, exist_ok=False)
    _save(folder / "universe.panel.json", dict(signal=signal, **universe))
    blocked = None
    states = {}
    for ticker in universe["companies"]:
        url = _url(ticker, "2y")
        record = dict(started=now(), url=url)
        if blocked:
            record["error"] = blocked
        else:
            try:
                _clock(grid, _stamp(record["started"]), _stamp(now()))
                raw = fetch(url)
                record.update(finished=now(), size=len(raw), sha256=hashlib.sha256(raw).hexdigest())
                _clock(grid, _stamp(record["started"]), _stamp(record["finished"]))
                with (folder / f"{ticker}.chart.json").open("xb") as out:
                    out.write(raw)
            except HTTPError as exc:
                record["error"] = f"HTTP_{exc.code}"
                if exc.code in (401, 402, 403, 429):
                    blocked = "provider_denied"
            except (OSError, ValueError) as exc:
                record["error"] = type(exc).__name__
            time.sleep(0.55)
        record.setdefault("finished", now())
        _save(folder / f"{ticker}.receipt.json", record)
        states[ticker] = record.get("error", "CAPTURED")
    return dict(status="SUCCESS" if all(x == "CAPTURED" for x in states.values()) else "PARTIAL",
                signal=signal, captures=states)


def _chart(folder, ticker, grid, is_benchmark):
    receipt = json.loads(_read(folder / f"{ticker}.receipt.json", 16384), object_pairs_hook=_unique)
    if receipt.get("error"):
        error = str(receipt["error"])
        raise ValueError(error if re.fullmatch(r"HTTP_[0-9]{3}|provider_denied", error) else "capture_failed")
    _require(receipt["url"] in {_url(ticker, span) for span in ("1y", "2y")}, "unexpected_source")
    started, finished = _stamp(receipt["started"]), _stamp(receipt["finished"])
    _clock(grid, started, finished)
    raw = _read(folder / f"{ticker}.chart.json", LIMIT)
    _require(len(raw) == receipt["size"] and hashlib.sha256(raw).hexdigest() == receipt["sha256"],
             "receipt_mismatch")
    chart = json.loads(raw, object_pairs_hook=_unique)["chart"]
    _require(not chart.get("error") and len(chart["result"]) == 1, "chart_error")
    data = chart["result"][0]
    meta = data["meta"]
    _require(meta["symbol"] == ticker and meta["currency"] == "USD"
             and meta["exchangeName"] in {"NYQ", "NMS", "NGM", "NCM", "PCX", "ASE", "BTS"}
             and meta["exchangeTimezoneName"] == "America/New_York" and meta["dataGranularity"] == "1d"
             and meta["instrumentType"] in (("EQUITY", "ETF") if is_benchmark else ("EQUITY",)),
             "instrument_mismatch")
    last_trade = pd.Timestamp(meta["regularMarketTime"], unit="s", tz="UTC")
    _require(grid.close.iloc[-HORIZON-2] <= last_trade <= finished, "stale_market_clock")
    stamps = pd.to_datetime(data["timestamp"], unit="s", utc=True)
    quotes, = data["indicators"]["quote"]
    close = quotes["close"]
    _require(len(stamps) == len(close) and stamps.is_unique and stamps.is_monotonic_increasing,
             "invalid_session_order")
    expected = grid.open.iloc[:-HORIZON-1]
    schedule = dict(zip(expected, expected.index.strftime("%Y-%m-%d"), strict=True))
    prices = {}
    for t, value in zip(stamps, close, strict=True):
        if t < expected.iloc[0]:
            continue
        _require(t in schedule, "unknown_or_future_session")
        if value is not None:
            _require(type(value) in (int, float) and math.isfinite(value) and value > 0, "invalid_price")
            prices[schedule[t]] = value
    dividends, splits = {}, set()
    for kind, group in data.get("events", {}).items():
        _require(kind in ("dividends", "splits") or not group, "unsupported_corporate_action")
        for event in group.values():
            d = pd.Timestamp(event["date"], unit="s", tz="UTC").tz_convert("America/New_York").date()
            if d < expected.index[0].date():
                continue
            key = d.isoformat()
            _require(key in schedule.values(), "event_outside_grid")
            if kind == "dividends":
                value = event["amount"]
                _require(key not in dividends and type(value) in (int, float)
                         and math.isfinite(value) and value >= 0, "invalid_or_duplicate_dividend")
                dividends[key] = value
            else:
                _require(key not in splits, "duplicate_split")
                splits.add(key)  # chart closes already reflect splits
    provenance = dict(source=receipt["url"], sha256=receipt["sha256"], collected_at=receipt["finished"],
                      requested_at=receipt["started"], receipt_digest=fingerprint(receipt),
                      exchange=meta["exchangeName"], announced_splits=len(splits),
                      cash_events=len(dividends), last_price_date=max(prices, default=None))
    return prices, dividends, provenance


def _frame(chart, days, *, strict=False):
    prices, dividends, _ = chart
    # Published zero-value events are ambiguous. This is distinct from no event.
    if strict and any(d in dividends and dividends[d] == 0 for d in days):
        return None, dict(status="INVALID", reason="zero_dividend_event", model=None)
    gaps = [d for d in days if d not in prices]
    if gaps:
        return None, dict(status="INSUFFICIENT_DATA", missing_count=len(gaps), first_missing=gaps[0],
                          last_missing=gaps[-1], model=None)
    frame = pd.DataFrame(dict(close=[prices[d] for d in days],
                              dividend=[dividends.get(d, 0.0) for d in days],
                              split_ratio=1.0), index=days)
    return frame, None


def _section(charts, problems, universe, days, count, cost_bps, *, strict=False):
    benchmark = universe["benchmark"]
    companies = [t for t in universe["companies"] if t != benchmark]
    samples, results = {}, {}
    for t in [benchmark, *companies]:
        if t in problems:
            results[t] = dict(status="UNAVAILABLE", reason=problems[t], model=None)
            continue
        try:
            frame, issue = _frame(charts[t], days, strict=strict)
            sample = None if issue else blocks(frame, days, count)
        except (TypeError, ArithmeticError, ValueError):
            sample, issue = None, dict(status="INVALID", reason="invalid_wealth_path", model=None)
        if issue:
            results[t] = issue
            continue
        samples[t] = sample
        other = None if t == benchmark else samples.get(benchmark)
        results[t] = dict(status="COMPUTED", data_quality="LIMITED",
                          model=distribution(sample, other, cost_bps=cost_bps))
    missing = [t for t in companies if t not in samples]
    breadth = None
    if not missing and len(companies) > 1:
        breadth = joint({t: samples[t] for t in companies})
    return dict(start=days[0], end=days[-1], blocks=count, results=results,
                missing_companies=missing, benchmark_available=benchmark in samples, joint=breadth)


def _inputs(folder, cfg):
    universe = _universe(cfg)
    manifest = json.loads(_read(folder / "universe.panel.json", 128000), object_pairs_hook=_unique)
    _require(isinstance(manifest, dict) and isinstance(manifest.get("signal"), str), "invalid_manifest")
    signal = manifest["signal"]
    _require(manifest == dict(signal=signal, **universe), "watchlist_changed")
    grid = _grid(signal)
    charts, problems = {}, {}
    for ticker in universe["companies"]:
        try:
            charts[ticker] = _chart(folder, ticker, grid, ticker == universe["benchmark"])
        except (KeyError, IndexError, AttributeError, TypeError, ArithmeticError, OSError, ValueError) as exc:
            problems[ticker] = str(exc)[:90] if isinstance(exc, ValueError) else type(exc).__name__
    return manifest, grid, charts, problems


def analyze(folder, cfg, *, cost_bps=20):
    _require(type(cost_bps) in (float, int) and 0 <= cost_bps < 10000, "invalid_round_trip_cost")
    manifest, grid, charts, problems = _inputs(folder, cfg)
    signal, universe = manifest["signal"], _universe(cfg)
    days = grid.index.strftime("%Y-%m-%d").tolist()
    target = dict(from_close=days[-HORIZON-1], to_close=days[-1], sessions=HORIZON)
    panels = []
    for lag in LAGS:
        end = len(days) - HORIZON - 1 - lag
        windows = [_section(charts, problems, universe, days[end-HORIZON*n-1:end], n, cost_bps)
                   for n in WINDOWS]
        panels.append(dict(lag_sessions=lag, input_end=days[end-1], windows=windows))
    usable = [p for p in panels if not p["windows"][0]["missing_companies"]
              and p["windows"][0]["benchmark_available"]]
    source = {t: c[2] for t, c in charts.items()}
    any_result = any(x["model"] for p in panels for w in p["windows"]
                     for t, x in w["results"].items() if t != universe["benchmark"])
    complete = all(not w["missing_companies"] and w["benchmark_available"] for w in panels[0]["windows"])
    return dict(version=VERSION, status="SUCCESS" if complete else "PARTIAL" if any_result else "INSUFFICIENT_DATA",
                data_quality="LIMITED" if any_result else "MISSING", calibrated=False,
                computed_at=now(), cost_bps=cost_bps, signal=signal, target=target, calendar="XNYS",
                calendar_version=xc.__version__, universe=universe, sources=source, problems=problems,
                input_digest=fingerprint([manifest, source, problems, cost_bps, VERSION, xc.__version__]),
                primary_lag=0, latest_common_six_block_lag=usable[0]["lag_sessions"] if usable else None,
                panels=panels,
                assumptions=["USD total return, split-adjusted closes and reinvested ex-date dividends",
                             "conditionally iid blocks, Dirichlet(0.5 each), binary Beta(1,1)",
                             "uncalibrated, one upstream, unverified listing and corporate action coverage",
                             "overlapping lookbacks and lags, selection bias, no regime or earnings model",
                             "gross returns except separate cost scenario; no taxes or FX"])


def score(original, realized, cfg, expected_sha256):
    """Replay the primary estimate, with retrospective comparison diagnostics."""
    from research.core.evaluation import compare_models
    from .registration import forecasts, rows

    raw = _read(original / "forecast.panel.json", 12_000_000)
    _require(hashlib.sha256(raw).hexdigest() == expected_sha256, "forecast_digest_mismatch")
    saved = json.loads(raw, object_pairs_hook=_unique)
    _require(isinstance(saved, dict) and saved.get("version") == VERSION, "wrong_forecast_version")
    replay = analyze(original, cfg, cost_bps=saved.get("cost_bps"))
    created = _stamp(saved.get("computed_at"))
    grid = _grid(replay["signal"])
    _clock(grid, created, created)
    _require(all(_stamp(x["collected_at"]) <= created for x in replay["sources"].values()),
             "forecast_predates_capture")
    replay["computed_at"] = saved["computed_at"]
    _require(fingerprint(replay) == fingerprint(saved), "forecast_replay_mismatch")
    outcome, _, charts, problems = _inputs(realized, cfg)
    target_days = grid.index[-HORIZON-1:].strftime("%Y-%m-%d").tolist()
    _require(outcome["signal"] >= target_days[-1] and _stamp(now()) >= grid.close.iloc[-1],
             "outcome_not_mature")
    windows = saved["panels"][0]["windows"]
    benchmark = cfg["benchmark"]
    predictions = forecasts(windows, benchmark)
    all_predictions = dict(predictions)
    market = windows[0]["results"][benchmark]["model"]
    all_predictions[benchmark] = ({"probabilities": [x["probability"] for x in market["bands"]]}
                                  if market else {})
    scores = realizations(all_predictions, charts, problems, target_days)
    data = rows(saved["signal"], saved["target"], predictions, scores)
    count = len(data)
    n = sum(x["status"] == "SCORED" for x in scores.values())
    return dict(status="SUCCESS" if n == len(scores) else "PARTIAL" if count else "INSUFFICIENT_DATA",
                scored_equities=count, configured_equities=len(predictions),
                evaluation=compare_models(data), evaluation_mode="LEGACY_REPLAY",
                signal=saved["signal"], target=saved["target"], outcome_snapshot=outcome["signal"],
                version=VERSION, forecast_sha256=expected_sha256, calibrated=False,
                scored_including_benchmark=n, results=scores,
                limits=["operator_attested_time", "overlapping_origins", "single_upstream_revisions"])


def realizations(predictions, charts, problems, target_days, *, strict=False):
    """Use every closing mark, preserving outcome failures by security."""
    from research.core.finance import total_wealth

    scores = {}
    for ticker, item in predictions.items():
        if "probabilities" not in item:
            scores[ticker] = dict(status="NO_ORIGINAL_ESTIMATE")
        elif ticker not in charts:
            scores[ticker] = dict(status="OUTCOME_MISSING", reason=problems[ticker])
        else:
            frame, issue = _frame(charts[ticker], target_days, strict=strict)
            if issue:
                scores[ticker] = {"reason": "outcome_grid_gap", **issue}
                continue
            try:
                wealth = total_wealth(frame, basis="split_adjusted")
                r = round(float(wealth.iloc[-1] / wealth.iloc[0]) - 1, 12)
                scores[ticker] = dict(status="SCORED", source=charts[ticker][2],
                                      **score_loss(sum(item["probabilities"][:2]), r))
            except (ValueError, TypeError, ArithmeticError):
                scores[ticker] = dict(status="OUTCOME_MISSING", reason="invalid_outcome_path")
    return scores


def render(report):
    benchmark = report["universe"]["benchmark"]
    target = report["target"]
    print(f"Signal {report['signal']} | {target['from_close']} to {target['to_close']} | USD, 21 sessions")
    print(f"{report['status']} | exploratory, uncalibrated | comparison: {benchmark}")
    print("Loss 95% interval concerns the model parameter. DD = drawdown of at least 10%.")
    for panel in report["panels"]:
        lag = panel["lag_sessions"]
        label = "primary" if lag == 0 else f"lag {lag} sensitivity"
        print(f"\n{label} | inputs through {panel['input_end']}")
        print("Ticker   Loss 6     95% range   Loss 12  Loss 18  Trail 6    DD 6")
        short, mid, long = panel["windows"]
        for t in report["universe"]["companies"]:
            m = short["results"][t]
            if m["model"] is None:
                print(f"{t:8} {m['status']} {m.get('first_missing', m.get('reason', ''))}")
                continue
            base = m["model"]
            lo, hi = base["loss"]["parameter_interval_95"]
            def loss(w):
                obj = w["results"][t]["model"]
                return f"{obj['loss']['probability']:.1%}" if obj else "n/a"
            trail = f"{base['paired']['underperform']['probability']:.1%}" if base["paired"] else "n/a"
            print(f"{t:8} {loss(short):>6}  {lo:5.1%}–{hi:5.1%}  {loss(mid):>7}  {loss(long):>7}"
                  f"  {trail:>7}  {base['drawdown_at_least_10pct']['probability']:>6.1%}")
        if short["joint"]:
            event = short["joint"]["at_least_half_negative"]
            print(f"At least half negative: {event['count']}/{event['n']} observed, "
                  f"{event['probability']:.1%} model estimate")
    print("6/12/18 are nested historical block counts. Trail = underperform benchmark. See --json for bands and gaps.")
