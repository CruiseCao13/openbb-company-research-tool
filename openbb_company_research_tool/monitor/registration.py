"""Manual portfolio of dated forecasts. No network, scheduler or execution."""
from __future__ import annotations

from hashlib import sha256
import json
from math import fsum
import os
import tempfile

from research.core.evaluation import compare_models, shrink
from research.core.probabilities import HORIZON, VERSION
from . import panel
from .store import encode, fingerprint, locked

RULE = "equity-evaluation/1"
SUFFIX = ".panel.json"


def _bands(window, ticker):
    model = window["results"][ticker]["model"]
    return [x["probability"] for x in model["bands"]] if model else None


def forecasts(windows, benchmark):
    """Use only the unshifted origin windows. Freeze peers before any outcomes."""
    short, _, long = windows
    if (short["blocks"], long["blocks"]) != (6, 18) or short["end"] != long["end"]:
        raise ValueError("window_mismatch")
    symbols = sorted(set(short["results"]) - {benchmark})
    histories = {t: _bands(long, t) for t in symbols}
    market = _bands(short, benchmark)
    out = {}
    for ticker in symbols:
        primary = _bands(short, ticker)
        if not primary:
            item = short["results"][ticker]
            out[ticker] = dict(reason=item["status"], detail=item.get("reason", item.get("first_missing")))
            continue
        refs = dict(uniform=[0.25]*4)
        if histories[ticker]:
            refs["history18"] = histories[ticker]
        if market:
            refs["market"] = market
        others = [t for t in symbols if t != ticker and histories[t]]
        if len(others) >= 3:
            refs["peers18"] = [fsum(v)/len(others) for v in zip(*(histories[t] for t in others), strict=True)]
        out[ticker] = dict(probabilities=primary, references=refs, peers=others, shrink18=shrink(refs))
    return out


def rows(origin, target, predictions, results):
    return [dict(origin=origin, start=target["from_close"], end=target["to_close"], ticker=t,
                 probabilities=p["probabilities"], references=p["references"],
                 realized_return=results[t]["realized_return"])
            for t, p in predictions.items() if results[t]["status"] == "SCORED"]


def _record(folder, cfg, previous, registered=None):
    """Store primary and challenger inputs, calendar and valid raw receipt digests."""
    panel._require(not folder.is_symlink(), "linked_snapshot")
    manifest, grid, charts, problems = panel._inputs(folder, cfg)
    signal = manifest["signal"]
    panel._require(signal == folder.name, "snapshot_directory_must_equal_signal")
    days = grid.index.strftime("%Y-%m-%d").tolist()
    end = len(days)-HORIZON-1
    universe = panel._universe(cfg)
    windows = [panel._section(charts, problems, universe, days[end-HORIZON*n-1:end],
                              n, 20, strict=True) for n in panel.WINDOWS]
    sources = {t: item[2] for t, item in charts.items()}
    target = dict(from_close=days[end], to_close=days[-1], sessions=HORIZON)
    predictions = forecasts(windows, cfg["benchmark"])
    stamp = panel.now() if registered is None else registered
    ts = panel._stamp(stamp)
    panel._clock(grid, ts, ts)
    panel._require(all(panel._stamp(x["collected_at"]) <= ts for x in sources.values()),
                   "registration_predates_capture")
    record = dict(protocol=RULE, model=VERSION, calendar=panel.xc.__version__,
                  universe=universe, signal=signal, target=target, registered=stamp,
                  previous=previous, sources=sources, problems=problems, forecasts=predictions)
    return record, grid, charts, problems


def _chain(ledger, head, cfg):
    """A separately retained tip is required. A local file alone proves no timestamp."""
    panel._require(ledger.is_dir() and not ledger.is_symlink(), "missing_or_linked_ledger")
    previous = None
    records = {}
    for path in sorted(ledger.glob("*"+SUFFIX)):
        raw = panel._read(path, panel.LIMIT)
        item = json.loads(raw, object_pairs_hook=panel._unique)
        panel._require(isinstance(item, dict) and item.get("protocol") == RULE
                       and item.get("universe") == panel._universe(cfg), "wrong_ledger")
        panel._require(item.get("model") == VERSION and item.get("calendar") == panel.xc.__version__,
                       "incompatible_model_or_calendar")
        signal = item.get("signal")
        panel._require(isinstance(signal, str) and path.name == signal+SUFFIX
                       and item.get("previous") == previous, "chain_mismatch")
        records[signal] = item
        previous = sha256(raw).hexdigest()
    panel._require(previous == head, "ledger_head_mismatch")
    return records


def register(folder, ledger, cfg, head=None):
    """Single explicit append, even if the origin is unusable as a forecast."""
    panel._require(ledger.resolve() != folder.resolve(), "separate_ledger_required")
    panel._require(not ledger.is_symlink(), "linked_ledger")
    ledger.mkdir(mode=0o700, exist_ok=True)
    with locked(ledger/"series"):
        records = _chain(ledger, head, cfg)
        panel._require(not records or folder.name > max(records), "expected_chronological_append")
        item, grid, _, _ = _record(folder, cfg, head)
        raw = (encode(item)+"\n").encode()
        panel._require(len(raw) <= panel.LIMIT, "oversized_registration")
        path = ledger/(item["signal"]+SUFFIX)
        # Publish a complete file exclusively. An interrupted write must not
        # introduce a truncated record that prevents future chain checks.
        with tempfile.NamedTemporaryFile(dir=ledger, prefix=".pending-") as temp:
            temp.write(raw)
            temp.flush()
            os.fsync(temp.fileno())
            moment = panel._stamp(panel.now())
            panel._clock(grid, moment, moment)
            os.link(temp.name, path)
    preds = item["forecasts"]
    n = sum("probabilities" in p for p in preds.values())
    return dict(status=_status(n, len(preds)), protocol=RULE, head=sha256(raw).hexdigest(),
                registered=item["registered"], signal=item["signal"], target=item["target"],
                primary_equities=n, configured_equities=len(preds), forecasts=preds,
                benchmark=cfg["benchmark"], calibrated=False)


def _status(n, possible):
    return "INSUFFICIENT_DATA" if not n else "SUCCESS" if n == possible else "PARTIAL"


def evaluate_ledger(root, ledger, cfg, head):
    """Verify every registration and use only exact maturity snapshots as outcomes."""
    records = _chain(ledger, head, cfg)
    panel._require(bool(records), "empty_ledger")
    outcomes, scored, waiting = [], [], {}
    mature = pending = primary = 0
    asof = panel._stamp(panel.now())
    for day, saved in records.items():
        replay, grid, charts, problems = _record(root/day, cfg, saved["previous"], saved["registered"])
        panel._require(fingerprint(replay) == fingerprint(saved), "registration_replay_mismatch")
        if day in waiting:
            original, dates = waiting.pop(day)
            actual = panel.realizations(original["forecasts"], charts, problems, dates, strict=True)
            scored.extend(rows(original["signal"], original["target"], original["forecasts"], actual))
            n = sum(x["status"] == "SCORED" for x in actual.values())
            outcomes.append(dict(signal=original["signal"], end=day, results=actual,
                                 status=_status(n, len(actual))))
        if grid.close.iloc[-1] > asof:
            pending += 1
            continue
        primary += sum("probabilities" in x for x in saved["forecasts"].values())
        mature += 1
        dates = grid.index[-HORIZON-1:].strftime("%Y-%m-%d").tolist()
        panel._require(dates[-1] not in waiting, "duplicate_maturity")
        waiting[dates[-1]] = (saved, dates)
    for day, (original, _) in waiting.items():
        outcomes.append(dict(signal=original["signal"], end=day, status="MISSING_MATURITY"))
    possible = mature*(len(cfg["companies"])-1)
    return dict(status=_status(len(scored), possible), protocol=RULE, head=head,
                registered_origins=len(records), pending_origins=pending,
                mature_origins=mature, possible_equities=possible, primary_equities=primary,
                scored_equities=len(scored), benchmark=cfg["benchmark"],
                coverage=len(scored)/possible if possible else None, calibrated=False,
                models=compare_models(scored), outcomes=sorted(outcomes, key=lambda x:x["signal"]),
                limits=["local_clock_attestation", "one_provider", "conditional_on_coverage",
                        "overlapping_origins", "exploratory_comparisons"])
