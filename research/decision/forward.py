"""Private WHR observations. Network access only via the explicit capture command.

The initial folder holds the first record and its two previously captured inputs.
Subsequent capture commands append one YYYY-MM-DD subdirectory per XNYS close.
Retain the printed head digest separately and provide it on the next capture.
No dates, identities, prices, benchmark or policy may be supplied on the CLI.
"""

import argparse
import json
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

import exchange_calendars as xc
import numpy as np
import pandas as pd

from . import _unique

POLICY = Path(__file__).with_name("protocol.json")
DIGEST = "19dba4c640e5d5bf855317bf7bf99ab957fb2a8805539027ffd8d0da243bfaf2"
COMMIT = "ff54d578c9b40be32d63fe2c7448ad110e9ac1a0"
FREEZE = pd.Timestamp("2026-12-21T04:08:36Z")
FIRST = "2026-12-18"
SOURCES = {
    "WHR.json": "https://query1.finance.yahoo.com/v8/finance/chart/WHR?range=1y&interval=1d&events=div%2Csplits",
    "SEC.json": "https://data.sec.gov/submissions/CIK0000106640.json",
}


def _now():
    return pd.Timestamp(datetime.now(timezone.utc))


def _time(value):
    stamp = pd.Timestamp(value)
    if pd.isna(stamp) or stamp.tzinfo is None or stamp.utcoffset().total_seconds() != 0:
        raise ValueError("UTC timestamp required")
    return stamp


def _window(now):
    start = (now - pd.Timedelta(days=410)).date()
    end = (now + pd.Timedelta(days=90)).date()
    schedule = xc.get_calendar("XNYS", start=start, end=end).schedule
    i = int(schedule.close.searchsorted(now, side="left")) - 1
    if i < 126 or not schedule.close.iloc[i] < now < schedule.open.iloc[i + 1]:
        raise ValueError("outside the XNYS post-close capture window")
    return schedule.iloc[i - 126:i + 23]


def _write(path, value):
    body = (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    with path.open("xb") as output:
        output.write(body)
    return sha256(body).hexdigest()


def _read(folder, window, now, evidence):
    docs = {}
    for name, url in SOURCES.items():
        receipt = (folder / (name + ".request.json")).read_bytes()
        info = json.loads(receipt, object_pairs_hook=_unique)
        evidence[name] = dict(receipt_sha256=sha256(receipt).hexdigest(), **{
            k: info.get(k) for k in ("url", "requested", "finished", "status", "sha256", "bytes")
        })
        start, end = _time(info["requested"]), _time(info["finished"])
        if not max(FREEZE, window.close.iloc[126]) < start <= end <= now < window.open.iloc[127]:
            raise ValueError("receipt_clock")
        if (info["method"] != "GET" or info["url"] != url or info.get("final_url") != url
                or info.get("status") != 200):
            raise ValueError("request_failed_or_unexpected_source")
        raw = (folder / name).read_bytes()
        if len(raw) != info["bytes"] or sha256(raw).hexdigest() != info["sha256"]:
            raise ValueError("input_digest")
        docs[name] = json.loads(raw, object_pairs_hook=_unique)
    return docs


def _series(docs, window, capture):
    sec = docs["SEC.json"]
    chart = docs["WHR.json"]["chart"]
    if chart.get("error") or len(chart["result"]) != 1:
        raise ValueError("chart_failure")
    data = chart["result"][0]
    meta = data["meta"]
    identity = dict(symbol="WHR", exchangeName="NYQ", fullExchangeName="NYSE",
                    currency="USD", instrumentType="EQUITY", dataGranularity="1d",
                    exchangeTimezoneName="America/New_York", longName="Whirlpool Corporation")
    if (sec["cik"] != "0000106640" or sec["tickers"].count("WHR") != 1
            or len(sec["tickers"]) != len(sec["exchanges"])
            or sec["exchanges"][sec["tickers"].index("WHR")] != "NYSE"
            or any(meta.get(k) != v for k, v in identity.items())):
        raise ValueError("issuer_or_listing_mismatch")
    last = pd.Timestamp(meta["regularMarketTime"], unit="s", tz="UTC")
    if not window.close.iloc[126] <= last <= capture:
        raise ValueError("missing_current_close")
    ts = pd.to_datetime(data["timestamp"], unit="s", utc=True)
    adj, = data["indicators"]["adjclose"]
    values = np.asarray(adj["adjclose"])
    if (values.ndim != 1 or len(values) != len(ts) or len(ts) < 127
            or not ts.is_unique or not ts.is_monotonic_increasing
            or not (ts[-127:] == window.open.iloc[:127]).all()):
        raise ValueError("incomplete_session_grid")
    values = values[-127:].astype(float)
    if not np.isfinite(values).all() or (values <= 0).any():
        raise ValueError("invalid_adjusted_close")
    return pd.Series(values, index=window.index[:127].strftime("%Y-%m-%d"))


def _forecast(series):
    anchors = series.iloc[::21]
    if len(series) != 127 or len(anchors) != 7:
        raise ValueError("missing_history")
    changes = anchors.pct_change(fill_method=None).iloc[1:]
    if not np.isfinite(changes).all():
        raise ValueError("nonfinite_returns")
    losses = int((changes < 0).sum())
    return dict(closes=len(series), adjusted_close_anchors=anchors.to_dict(),
                block_returns=changes.tolist(), losses=losses, loss_frequency=losses / 6,
                benchmark=.5, calibrated=False)


def _outcomes(records, series, signal):
    resolved = {s["origin"] for r in records for s in r["outcomes"] if s["status"] == "SCORED"}
    results = []
    for r in records:
        origin = r["signal"]
        if origin in resolved or r["forecast"] is None or r["maturity"] > signal:
            continue
        item = dict(origin=origin, reference=r["reference"], maturity=r["maturity"],
                    status="OUTCOME_MISSING")
        if series is not None:
            path = series.loc[r["reference"]:r["maturity"]]
            if len(path) == 22 and path.index[0] == r["reference"] and path.index[-1] == r["maturity"]:
                realized = float(path.iloc[-1] / path.iloc[0] - 1)
                if np.isfinite(realized):
                    loss = int(realized < 0)
                    model = (r["forecast"]["loss_frequency"] - loss) ** 2
                    flat = (.5 - loss) ** 2
                    item.update(status="SCORED", adjusted_return=realized, loss=loss,
                                brier=model, benchmark_brier=flat, improvement=flat - model)
        results.append(item)
    return results


def _history(root, head):
    prior = []
    link = None
    for folder in [root, *sorted(root.glob("????-??-??"))]:
        # A capture interrupted before registration has no committed forecast.
        # Leave the partial folder intact and count its signal as missed. A
        # removed committed record still breaks the chain or the pinned head.
        if folder != root and not (folder / "record.json").exists():
            continue
        data = (folder / "record.json").read_bytes()
        record = json.loads(data, object_pairs_hook=_unique)
        if (record["previous_sha256"] != link or record["policy_sha256"] != DIGEST
                or record["signal"] != (FIRST if folder == root else folder.name)
                or record["action"] != "NO_ACTION" or record["execution_allowed"] is not False):
            raise ValueError("invalid predecessor")
        if record["forecast"] is not None:
            for name in SOURCES:
                original = record["inputs"][name]
                receipt = (folder / (name + ".request.json")).read_bytes()
                if (sha256(receipt).hexdigest() != original["receipt_sha256"]
                        or sha256((folder / name).read_bytes()).hexdigest() != original["sha256"]):
                    raise ValueError("changed prior input")
        link = sha256(data).hexdigest()
        prior.append(record)
    if link != head:
        raise ValueError("head digest mismatch")
    return prior


def _register(folder, prior, head, window):
    if sha256(POLICY.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("protocol changed")
    signal, reference, maturity = window.index[[126, 127, 148]].strftime("%Y-%m-%d")
    now = _now()
    if not max(FREEZE, window.close.iloc[126]) < now < window.open.iloc[127]:
        raise ValueError("capture window elapsed")
    if (not prior and signal != FIRST) or (prior and signal <= prior[-1]["signal"]):
        raise ValueError("cannot backfill or overwrite a forecast")
    evidence, forecast, series, gap = {}, None, None, None
    try:
        docs = _read(folder, window, now, evidence)
        captured = max(_time(v["finished"]) for v in evidence.values())
        series = _series(docs, window, _time(evidence["WHR.json"]["finished"]))
        forecast = _forecast(series)
    except (ValueError, KeyError, IndexError, TypeError, OSError, ArithmeticError) as exc:
        gap = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        captured = None
        series = None
    outcomes = _outcomes(prior, series, signal)
    paired = [s for r in prior for s in r["outcomes"] if s["status"] == "SCORED"]
    paired.extend(s for s in outcomes if s["status"] == "SCORED")
    comparison = dict(pairs=len(paired), independent_windows=False)
    if paired:
        for k in ["brier", "benchmark_brier", "improvement"]:
            comparison[k] = float(np.mean([s[k] for s in paired]))
        comparison["descriptive_hurdle"] = "POSITIVE" if comparison["improvement"] > 0 else "FAILED"
    skipped = []
    if prior:
        last = prior[-1]["signal"]
        sessions = xc.get_calendar("XNYS", start=last, end=signal).sessions
        skipped = sessions[1:-1].strftime("%Y-%m-%d").tolist()
    recorded = _now()
    if not now <= recorded < window.open.iloc[127]:
        raise ValueError("registration missed next open")
    record = dict(
        previous_sha256=head, policy_file="research/decision/protocol.json",
        policy_sha256=DIGEST, freeze_commit=COMMIT, frozen_at=FREEZE.isoformat(),
        recorded_at=recorded.isoformat(), captured_at=captured.isoformat() if captured else None,
        inputs=evidence, calendar="XNYS", calendar_version=xc.__version__, signal=signal,
        signal_close=window.close.iloc[126].isoformat(), next_open=window.open.iloc[127].isoformat(),
        reference=reference, reference_close=window.close.iloc[127].isoformat(),
        maturity=maturity, maturity_close=window.close.iloc[148].isoformat(),
        cik="0000106640", symbol="WHR", listing="NYSE common only", forecast=forecast,
        status="EXCLUDED" if gap else "AUXILIARY_ONLY", exclusion=gap,
        horizon_sessions=21, missed_signals=skipped, outcomes=outcomes, comparison=comparison,
        blockers=["independent_class_and_quote_confirmation", "corporate_action_validation",
                  "joint_market_and_cash_history", "current_valuation", "portfolio_risk_gates"],
        action="NO_ACTION", execution_allowed=False,
    )
    return _write(folder / "record.json", record), record["status"]


class _Direct(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _fetch(folder, contact):
    # Fixed direct endpoints only. Identify SEC requests to SEC alone.
    for name, url in SOURCES.items():
        agent = contact if name == "SEC.json" else "ResearchObservation/1.0"
        info = dict(url=url, method="GET", requested=_now().isoformat())
        try:
            req = Request(url, headers={"User-Agent": agent})
            with build_opener(_Direct()).open(req, timeout=25) as response:
                body = response.read()
                info.update(status=response.status, final_url=response.url, bytes=len(body),
                            sha256=sha256(body).hexdigest())
            with (folder / name).open("xb") as output:
                output.write(body)
        except OSError as exc:
            info.update(status=getattr(exc, "code", None), error=type(exc).__name__)
        finally:
            info["finished"] = _now().isoformat()
            _write(folder / (name + ".request.json"), info)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["register-first", "capture"])
    p.add_argument("--ledger", type=Path, required=True)
    p.add_argument("--head", help="externally retained SHA-256 of previous record")
    p.add_argument("--contact", help="authorized SEC request identifier")
    args = p.parse_args(argv)
    root = args.ledger.resolve()
    if root.is_relative_to(Path(__file__).resolve().parents[2]):
        p.error("private ledger must be outside checkout")
    now = _now()
    window = _window(now)
    if sha256(POLICY.read_bytes()).hexdigest() != DIGEST or now <= FREEZE:
        p.error("missing policy freeze")
    if args.mode == "register-first":
        if args.head or args.contact or (root / "record.json").exists():
            p.error("first receipt registration is offline and write-once")
        folder, prior = root, []
    else:
        if not args.head or not args.contact or not args.contact.strip():
            p.error("capture requires --head and --contact")
        prior = _history(root, args.head)
        day = window.index[126].strftime("%Y-%m-%d")
        if prior[-1]["signal"] >= day:
            p.error("already registered or stale")
        folder = root / day
        folder.mkdir(mode=0o700)
        _fetch(folder, args.contact)
    digest, status = _register(folder, prior, args.head, window)
    print(json.dumps(dict(record_sha256=digest, status=status, action="NO_ACTION")))
    return 0 if status == "AUXILIARY_ONLY" else 2


if __name__ == "__main__":
    raise SystemExit(main())
