"""Independent offline validation of a long-form forecast CSV. No project imports.

python3 validation/verify_features.py forecasts.csv > check.json
python3 validation/verify_features.py forecasts.csv --check-prefix perturbed.csv --through YYYY-MM-DD

The optional second run should use identical inputs through the cutoff, with
future data independently perturbed. Probabilities at or before the cutoff
must stay fixed even if the attached realized outcomes change. A pass checks
only that perturbation, not source availability or revised historical prices.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from csv import DictReader
from datetime import date
from decimal import Decimal
import json
from math import floor, fsum, isfinite, log, sqrt
from statistics import NormalDist

FIELDS = ("origin", "start", "end", "ticker", "realized_return", "model", "p0", "p1", "p2", "p3")
NAMES = ("brier", "rps", "log_loss", "band_log_loss")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def iso(s):
    check(s == date.fromisoformat(s).isoformat(), "noncanonical ISO date")
    return s


def read(path, through=None):
    forecasts, outcomes, windows = {}, {}, {}
    models = Counter()
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = DictReader(f, strict=True)
        columns = reader.fieldnames or []
        check(len(set(columns)) == len(columns) and set(FIELDS) <= set(columns), "invalid header")
        for r in reader:
            context = "line %d" % reader.line_num
            origin = iso(r["origin"])
            if through and origin > through:
                continue
            start, end = iso(r["start"]), iso(r["end"])
            check(origin < start < end, "target timing: " + context)
            check(windows.setdefault(origin, (start, end)) == (start, end), "conflicting horizon: " + context)
            name, ticker = r["model"], r["ticker"]
            check(name.strip() and ticker.strip(), "empty model or ticker: " + context)
            key = (origin, ticker)
            y = Decimal(r["realized_return"])
            check(y.is_finite() and y >= -1, "invalid outcome: " + context)
            # Archive contract rounds total returns to 12 decimals before classifying.
            y = round(y, 12)
            check(outcomes.setdefault(key, y) == y, "inconsistent realized returns: " + context)
            probs = tuple(float(r[k]) for k in FIELDS[-4:])
            check(all(isfinite(v) and 0 < v < 1 for v in probs)
                  and abs(fsum(probs)-1) <= 1e-12, "invalid probability vector: " + context)
            by_name = forecasts.setdefault(key, {})
            check(name not in by_name, "duplicate model, origin and ticker: " + context)
            by_name[name] = probs
            models[name] += 1
    check(forecasts and "climate" in models, "missing forecasts or climate baseline")
    return forecasts, outcomes, windows, models


def losses(probs, outcome):
    thresholds = (Decimal("-0.1"), Decimal("0"), Decimal("0.1"))
    cumulative = (probs[0], probs[0]+probs[1], sum(probs[:3]))
    events = [int(outcome < x) for x in thresholds]
    errors = [(q-y)**2 for q, y in zip(cumulative, events)]
    category = 3 - sum(events)
    truth_mass = sum(probs[:2]) if outcome < 0 else sum(probs[2:])
    return errors[1], sum(errors)/3, -log(truth_mass), -log(probs[category])


def average(xs):
    return fsum(xs)/len(xs)


def interval(gaps):
    """Bartlett via squared sums of all zero-padded sliding windows."""
    n = len(gaps)
    mu = average(gaps)
    out = dict(n=n, improvement=mu, lags=None, ci95=None)
    if n < 30:
        return dict(out, status="INSUFFICIENT_PERIODS")
    lag = floor(4 * (n / 100)**(2/9))
    out["lags"] = lag
    if max(gaps) == min(gaps):
        return dict(out, status="NO_VARIATION")
    centered = [0.0]*lag + [x - mu for x in gaps] + [0.0]*lag
    squares = [fsum(centered[i:i+lag+1])**2 for i in range(n+lag)]
    se = sqrt(average(squares) * (n+lag) / (lag+1)) / n
    margin = NormalDist().inv_cdf(.975) * se
    return dict(out, status="DESCRIPTIVE", ci95=[mu-margin, mu+margin])


def validate(path, other=None, through=None):
    forecasts, outcomes, windows, counts = read(path)
    timing = {"status": "ORDER_ONLY"}
    if other:
        alt, ys, ws, _ = read(other, iso(through))
        earlier = {key: val for key, val in forecasts.items() if key[0] <= through}
        check(earlier.keys() == alt.keys(), "perturbation changed prior row coverage")
        check({t: w for t, w in windows.items() if t <= through} == ws, "prior target dates changed")
        check(earlier == alt, "prior forecasts changed under future perturbation")
        changed = [key for key in earlier if ys[key] != outcomes[key]]
        check(all(windows[k[0]][1] > through for k in changed), "pre-cutoff outcomes changed")
        check(changed, "perturbation never affected any pre-cutoff forecast outcome")
        timing = dict(status="PREFIX_INVARIANT", through=through,
                      origins=len(ws), rows=len(earlier), outcomes_changed=len(changed))

    # Intersect all models at the (origin, ticker) level before computing losses.
    paired = defaultdict(list)
    for key, model_rows in forecasts.items():
        if len(model_rows) == len(counts):
            paired[key[0]].append(key)
    check(paired, "no shared observations")
    dates = sorted(paired, key=lambda t: (windows[t][0], t))
    retained = []
    for t in dates:
        if not retained or windows[t][0] >= windows[retained[-1]][1]:
            retained.append(t)
    n = sum(len(keys) for keys in paired.values())
    result = dict(input_rows=sum(counts.values()), input_rows_by_model=dict(counts),
                  common_rows_per_model=n, origins=len(paired),
                  excluded_origin_ticker_pairs=len(forecasts)-n,
                  nonoverlap_origins=len(retained), timing=timing,
                  difference="climate minus model loss, positive favors model", models={})
    daily = {}
    for name in sorted(counts):
        data = {}
        for t in dates:
            scores = [losses(forecasts[k][name], outcomes[k]) for k in paired[t]]
            data[t] = tuple(average(column) for column in zip(*scores))
        daily[name] = data
    for name, data in daily.items():
        summary = {label: average([data[t][i] for t in dates]) for i, label in enumerate(NAMES)}
        gaps = {}
        for i, label in enumerate(NAMES[:2]):
            gaps[label] = interval([daily["climate"][t][i] - data[t][i] for t in retained])
        result["models"][name] = dict(rows=n, origins=len(dates), scores=summary,
                                      nonoverlap_vs_climate=gaps)
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("csv")
    parser.add_argument("--check-prefix", metavar="SECOND_CSV")
    parser.add_argument("--through", metavar="YYYY-MM-DD")
    args = parser.parse_args()
    if bool(args.through) != bool(args.check_prefix):
        parser.error("supply --check-prefix and --through together")
    print(json.dumps(validate(args.csv, args.check_prefix, args.through),
                     allow_nan=False, indent=2, sort_keys=True))
