"""Paired diagnostics for frozen, matured four-band return forecasts.

The caller verifies observation times, the exchange calendar and benchmark
provenance. This module fits nothing and never derives a reference forecast
from the realized sample. Scores are losses. Positive improvements favor the
model. Intervals are descriptive per comparison with no multiplicity correction.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from datetime import date
from math import fsum, isfinite, log, sqrt
from statistics import fmean

_METRICS = ("brier", "log_loss", "rps", "band_log_loss")
_EDGES = (0.2, 0.4, 0.6, 0.8)
_MIN_PERIODS = 30


def _date(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("invalid_date")
    return value


def _number(value):
    if type(value) in (int, float):
        try:
            if isfinite(value):
                return float(value)
        except OverflowError:
            pass
    raise ValueError("invalid_number")


def _probabilities(values):
    if not isinstance(values, (list, tuple)) or len(values) != 4:
        raise ValueError("expected_four_bands")
    p = tuple(map(_number, values))
    if min(p) <= 0 or max(p) >= 1 or abs(fsum(p) - 1) > 1e-12:
        raise ValueError("invalid_probabilities")
    total = fsum(p)
    return tuple(v / total for v in p)


def _score(p, band):
    """Mean squared CDF error over three ordered cutoffs. Logs use nats."""
    loss, nonloss = fsum(p[:2]), fsum(p[2:])
    # Sum the smaller tail directly, even when 1 - the larger rounds to zero.
    wrong = nonloss if band < 2 else loss
    actual = loss if band < 2 else nonloss
    rps = fmean(
        (fsum(p[i:]) if band < i else fsum(p[:i])) ** 2
        for i in (1, 2, 3)
    )
    return dict(brier=wrong**2, log_loss=-log(actual),
                rps=rps, band_log_loss=-log(p[band]))


def _prepare(rows):
    groups = defaultdict(list)
    intervals, seen, names = {}, set(), set()
    required = {"origin", "start", "end", "ticker", "probabilities", "references", "realized_return"}
    for row in rows:
        if not isinstance(row, dict) or not required.issubset(row):
            raise ValueError("incomplete_row")
        origin, start, end = (_date(row[key]) for key in ("origin", "start", "end"))
        if not origin < start < end:
            raise ValueError("invalid_target_order")
        if intervals.setdefault(origin, (start, end)) != (start, end):
            raise ValueError("conflicting_target")
        ticker = row["ticker"]
        if not isinstance(ticker, str) or not ticker or ticker != ticker.strip().upper():
            raise ValueError("invalid_ticker")
        if (origin, ticker) in seen:
            raise ValueError("duplicate_forecast")
        seen.add((origin, ticker))
        realized = _number(row["realized_return"])
        if realized < -1:
            raise ValueError("invalid_total_return")
        band = bisect_right((-0.1, 0.0, 0.1), round(realized, 12))
        p = _probabilities(row["probabilities"])
        refs = row["references"]
        if not isinstance(refs, dict) or "uniform" not in refs:
            raise ValueError("missing_uniform")
        if any(not isinstance(k, str) or not k.strip() for k in refs):
            raise ValueError("invalid_reference_name")
        refs = {k: _probabilities(v) for k, v in refs.items()}
        if refs["uniform"] != (0.25,) * 4:
            raise ValueError("invalid_uniform")
        names.update(refs)
        groups[origin].append((fsum(p[:2]), int(band < 2), _score(p, band),
                               {k: _score(v, band) for k, v in refs.items()}))

    # Choose the same dates before filtering by any reference's availability.
    # Adjacent holding intervals may share a closing mark but no return.
    keep = set()
    previous_end = ""
    for origin in sorted(intervals):
        start, end = intervals[origin]
        if start >= previous_end:
            keep.add(origin)
            previous_end = end
    return groups, keep, sorted(names)


def _calibration(groups, scores):
    """Murphy decomposition of forecasts replaced by their weighted bin means."""
    bins = [[] for _ in range(len(_EDGES) + 1)]
    for group in groups.values():
        weight = 1 / len(groups) / len(group)
        for p, y, _, _ in group:
            bins[bisect_right(_EDGES, p)].append((weight, p, y))

    table = []
    for left, right, entries in zip((0.0, *_EDGES), (*_EDGES, 1.0), bins):
        if not entries:
            continue
        mass = fsum(w for w, _, _ in entries)
        table.append(dict(lower=left, upper=right, rows=len(entries), weight=mass,
                          forecast=fsum(w*p for w, p, _ in entries) / mass,
                          observed=fsum(w*y for w, _, y in entries) / mass))
    forecast = fsum(b["weight"] * b["forecast"] for b in table)
    observed = fsum(b["weight"] * b["observed"] for b in table)
    reliability = fsum(b["weight"] * (b["forecast"] - b["observed"])**2 for b in table)
    resolution = fsum(b["weight"] * (b["observed"] - observed)**2 for b in table)
    uncertainty = observed * (1 - observed)
    binned = reliability - resolution + uncertainty
    return dict(forecast_mean=forecast, observed_rate=observed, bias=forecast-observed,
                bins=table, reliability=reliability, resolution=resolution,
                uncertainty=uncertainty, binned_brier=binned,
                within_bin_difference=scores["brier"] - binned)


def _hac(gaps):
    """Bartlett Newey-West on ordered retained periods, denominator n, normal CI."""
    n = len(gaps)
    mean = fmean(gaps) if n else None
    out = dict(n=n, improvement=mean, lags=None, ci95=None)
    if n < _MIN_PERIODS:
        return dict(out, status="INSUFFICIENT_PERIODS")
    lags = int(4 * (n / 100)**(2/9))
    out["lags"] = lags
    centered = [x - mean for x in gaps]
    total = fsum(x*x for x in centered)
    for lag in range(1, lags+1):
        covariance_sum = fsum(centered[i] * centered[i-lag] for i in range(lag, n))
        total += 2 * (1 - lag/(lags+1)) * covariance_sum
    if total <= 0 or min(gaps) == max(gaps):
        return dict(out, status="NO_VARIATION")
    radius = 1.959963984540054 * sqrt(total) / n
    out["ci95"] = [mean-radius, mean+radius]
    return dict(out, status="DESCRIPTIVE")


def _compare(groups, keep, name, total_rows):
    pairs = {}
    for origin in sorted(groups):
        available = [(model, refs[name]) for _, _, model, refs in groups[origin] if name in refs]
        if available:
            pairs[origin] = available
    count = sum(map(len, pairs.values()))
    metrics = {}
    for key in _METRICS:
        daily = {
            origin: (fmean(m[key] for m, _ in entries), fmean(r[key] for _, r in entries))
            for origin, entries in pairs.items()
        }
        model = fmean(m for m, _ in daily.values())
        reference = fmean(r for _, r in daily.values())
        delta = fmean(r - m for m, r in daily.values())
        skill = delta / reference if reference > 0 else None
        metrics[key] = dict(
            model=model, reference=reference, improvement=delta,
            skill=skill if skill is not None and isfinite(skill) else None,
            hac=_hac([r-m for t, (m, r) in daily.items() if t in keep]),
        )
    return dict(rows=count, origins=len(pairs), coverage=count/total_rows,
                nonoverlap_origins=len(keep.intersection(pairs)), metrics=metrics)


def evaluate(rows):
    """Evaluate one method and horizon. Each origin has equal total weight.

    One row per (origin, ticker) includes ISO origin/start/end, a decimal
    realized_return and four strictly positive probabilities for bins split
    at -10%, 0% and +10% (ties go to the higher bin). 'references' must
    include 'uniform' = [0.25]*4. Omit unavailable optional reference keys.
    Supply only forecasts fixed before the outcome. Calibration bins are
    left-closed, of width 0.2. Empty bins are omitted. Skill is 1 - model
    loss / reference loss, undefined ratios become null. HAC estimates use
    a separate non-overlapping subsample with at least 30 paired periods.
    """
    if not isinstance(rows, list):
        raise ValueError("expected_rows")
    groups, keep, names = _prepare(rows)
    if not groups:
        return dict(status="INSUFFICIENT_DATA", rows=0, origins=0, nonoverlap_origins=0,
                    scores={}, calibration={}, comparisons={})
    comparisons = {name: _compare(groups, keep, name, len(rows)) for name in names}
    scores = {k: item["model"] for k, item in comparisons["uniform"]["metrics"].items()}
    return dict(status="SUCCESS", rows=len(rows), origins=len(groups),
                nonoverlap_origins=len(keep), scores=scores,
                calibration=_calibration(groups, scores), comparisons=comparisons)


def shrink(references):
    """Fixed linear pool. Each input is available at the origin or omitted."""
    if "history18" not in references or "peers18" not in references:
        return None
    own = _probabilities(references["history18"])
    peers = _probabilities(references["peers18"])
    return [(a+b)/2 for a, b in zip(own, peers, strict=True)]


def expanding_reference(rows):
    """Expanding frequencies from already settled, non-overlapping periods.

    Choose one day at a time, count the cross section as ONE observation.
    Signal-day close outcomes are available before the forecast cutoff.
    The table is reconstructed from the frozen series and never fit globally.
    """
    matured = defaultdict(list)
    for row in rows:
        matured[row["end"]].append(row)
    dates = iter(sorted(matured))
    next_date, last_end = next(dates, None), ""
    counts, periods, output = [0.5]*4, 0, []
    for row in sorted(rows, key=lambda x: x["origin"]):
        while next_date is not None and next_date <= row["origin"]:
            cohort = matured[next_date]
            if cohort[0]["start"] >= last_end:
                labels = [bisect_right((-.1, 0., .1), round(x["realized_return"], 12)) for x in cohort]
                for i in range(4):
                    counts[i] += labels.count(i)/len(labels)
                periods += 1
                last_end = next_date
            next_date = next(dates, None)
        refs = dict(row["references"])
        if "past_frequency" in refs or "primary6" in refs:
            raise ValueError("reserved_reference")
        if periods >= _MIN_PERIODS:
            refs["past_frequency"] = [v/(periods+2) for v in counts]
        output.append(dict(row, references=refs))
    return output


def compare_models(rows, *, with_history=True):
    """Primary remains the six-block model. Evaluate the challenger separately."""
    if with_history:
        rows = expanding_reference(rows)
    baseline = evaluate(rows)
    trials = []
    for row in rows:
        candidate = shrink(row["references"])
        if candidate is not None:
            refs = dict(row["references"], primary6=row["probabilities"])
            trials.append(dict(row, probabilities=candidate, references=refs))
    return dict(primary6=baseline, shrink18=evaluate(trials),
                shrink18_coverage=len(trials)/len(rows) if rows else None)
