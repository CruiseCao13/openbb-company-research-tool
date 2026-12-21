"""Turnover is activity, not direction. Filings are delayed holdings, not cash flow."""

from datetime import datetime
from hashlib import sha256
import xml.etree.ElementTree as ET
import numpy as np
from research.experiments.exp004.evidence import CUSIP
from research.experiments.exp003.replay import index_bars

# Vanguard 13F-HR, CIK 102909. Times from SEC submissions.
FILINGS = [
    (
        "q2",
        "2024-06-30",
        "2024-08-13T19:07:57+00:00",
        "0001104659-24-088892",
        "cbdd389b99aa38f31acd7460a53b4e7c3b0b824756b4298a997f3059db45fe8e",
    ),
    (
        "q3",
        "2024-09-30",
        "2024-11-13T16:58:36+00:00",
        "0001752724-24-248565",
        "d097dd86778077e0eb2fe99d62d41a78f5a0ce868cfa2f3eeb90513da58016d0",
    ),
]


def holdings(folder, cutoff):
    out = {s: [] for s in CUSIP}
    if folder is None:
        return out
    for file, period, accepted, accession, digest in FILINGS:
        if datetime.fromisoformat(accepted) > datetime.fromisoformat(cutoff):
            continue
        if not (folder / file).is_file():
            continue
        raw = (folder / file).read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError("invalid " + file + " holdings")
        counts = {c: 0 for c in CUSIP.values()}
        for row in ET.fromstring(raw):
            c = row.findtext("{*}cusip")
            if (
                c in counts
                and row.find("{*}putCall") is None
                and row.findtext(".//{*}sshPrnamtType") == "SH"
            ):
                counts[c] += int(row.findtext(".//{*}sshPrnamt"))
        for s, c in CUSIP.items():
            if counts[c] > 0:
                out[s].append(
                    dict(
                        period=period,
                        accepted=accepted,
                        accession=accession,
                        shares=counts[c],
                    )
                )
    return out


def activity(frame, path):
    f = frame.tail(80)
    if (
        len(f) != 80
        or not f.index.equals(path.tail(80).index)
        or not f.index.is_unique
        or not f.index.is_monotonic_increasing
    ):
        raise ValueError("unaligned activity sample")
    if (
        not np.isfinite(f[["close", "volume"]]).all().all()
        or (f[["close", "volume"]] <= 0).any().any()
    ):
        raise ValueError("invalid quote or volume")
    dollars = f.close * f.volume
    recent = dollars.iloc[-20:].median()
    prior = dollars.iloc[:-20].median()
    change = path.iloc[-1] / path.iloc[-21] - 1
    return dict(
        return20=change,
        median_volume20=f.volume.iloc[-20:].median(),
        turnover_proxy20=recent,
        turnover_proxy_prior60=prior,
        activity_ratio=recent / prior,
        high_activity=bool(recent > prior),
        decline=bool(change < 0),
        median_abs_return_per_million=(
            path.pct_change().abs().tail(20) / dollars.tail(20) * 1e6
        ).median(),
        sentiment_direction=None,
        net_flow=None,
        bid_ask_spread=None,
        market_depth=None,
    )


def compare(frames):
    bars = {s: index_bars(f) for s, f in frames.items()}
    ix = next(iter(bars.values())).index
    if any(not b.index.equals(ix) for b in bars.values()):
        raise ValueError("calendar mismatch")
    starts = np.flatnonzero(ix.to_period("M")[1:] != ix.to_period("M")[:-1]) + 1
    starts = starts[ix[starts].year >= 2023]
    if len(starts) != 24:
        raise ValueError("incomplete comparison")
    sums = np.zeros((24, 2))
    counts = np.zeros_like(sums)
    raw = []
    for m, i in enumerate(starts):
        records = {
            s: activity(frames[s].loc[: ix[i - 1]], b.Close.iloc[:i])
            for s, b in bars.items()
        }
        future = {
            s: (b.Open.iloc[starts[m + 1]] if m + 1 < len(starts) else b.Close.iloc[-1])
            / b.Open.iloc[i]
            - 1
            for s, b in bars.items()
        }
        basket = np.mean(list(future.values()))
        for s, a in records.items():
            if a["decline"]:
                j = int(a["high_activity"])
                sums[m, j] += future[s] - basket
                counts[m, j] += 1
            raw.append(
                dict(
                    asof=str(ix[i - 1].date()),
                    symbol=s,
                    **a,
                    forward=future[s],
                    equal_weight=basket,
                )
            )
    n = counts.sum(axis=0)
    report = dict(
        months=24,
        observations=len(raw),
        ordinary_n=int(n[0]),
        high_n=int(n[1]),
        difference=None,
        interval=None,
    )
    if min(n) > 0:
        mean = sums.sum(axis=0) / n
        sample = np.random.default_rng(1120).integers(0, 24, (5000, 24))
        denominators = counts[sample].sum(axis=1)
        ok = denominators.min(axis=1) > 0
        means = sums[sample].sum(axis=1)[ok] / denominators[ok]
        report.update(
            high=mean[1],
            ordinary=mean[0],
            difference=mean[1] - mean[0],
            valid_resamples=len(means),
            interval=np.quantile(means[:, 1] - means[:, 0], [0.025, 0.975]).tolist()
            if len(means)
            else None,
        )
    return report, raw
