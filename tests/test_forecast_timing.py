"""EXP-002 timing regressions and independent offline audit.

Run from repo root with requirements-exp002.txt installed:
    PYTHONPATH=. python tests/test_forecast_timing.py /path/to/exp002-output
The reference uses NumPy least squares and explicit Bartlett weights instead of
statsmodels OLS/HAC. Both use the same vendor series. No additional data rights
or package dependencies. Only the synthetic timing tests run in lightweight CI.
"""
import json
from pathlib import Path
from statistics import NormalDist
import sys
import unittest

import numpy as np
import pandas as pd

from research.experiments.momentum_probe import folds


class ForecastTiming(unittest.TestCase):
    def setUp(self):
        self.path = pd.Series(np.exp(np.random.default_rng(41).normal(
            0, .01, 680).cumsum()), index=pd.bdate_range("2020-01-01", periods=680))

    def test_all_boundaries(self):
        p = self.path
        pairs = list(folds(p))
        self.assertEqual(len(pairs), len(p) - 633)
        for t, (train, test) in enumerate(pairs, 631):
            self.assertEqual(test.name, p.index[t])
            self.assertTrue(train.index.equals(p.index[t-505:t-1]))
            self.assertAlmostEqual(train.target.iloc[-1], p.iloc[t]/p.iloc[t-1]-1)
            self.assertAlmostEqual(test.signal, p.iloc[t]/p.iloc[t-126]-1)
            self.assertAlmostEqual(test.target, p.iloc[t+2]/p.iloc[t+1]-1)

    def test_future_shock_changes_only_outcome_at_origin(self):
        before, a = next(folds(self.path))
        shocked = self.path.copy()
        shocked.iloc[632] *= 2
        after, b = next(folds(shocked))
        pd.testing.assert_frame_equal(before, after)
        self.assertEqual(a.signal, b.signal)
        self.assertNotEqual(a.target, b.target)

    def test_invalid_chronology(self):
        for p in (self.path[::-1], pd.concat([self.path, self.path.tail(1)])):
            with self.assertRaises(ValueError):
                list(folds(p))


def audit(folder):
    saved = json.loads((folder / "results.json").read_text())["exploratory_forecasts"]
    for symbol in ("AAPL", "MSFT", "NVDA"):
        frame = pd.read_csv(folder / (symbol + ".csv"), float_precision="round_trip")
        if len(frame) != 1258 or not frame.date.is_unique or not frame.date.is_monotonic_increasing:
            raise ValueError("unexpected EXP-002 sessions")
        close = frame.close.to_numpy()
        # Split-adjusted quotes. Compound gross daily returns directly.
        gross = (close[1:] + frame.dividend.to_numpy()[1:]) / close[:-1]
        momentum = np.lib.stride_tricks.sliding_window_view(gross, 126).prod(axis=1) - 1
        losses = []
        for t in range(631, len(close)-2):
            x = momentum[t-631:t-127]
            y = gross[t-504:t] - 1
            intercept, slope = np.linalg.lstsq(
                np.column_stack((np.ones(504), x)), y, rcond=None)[0]
            forecast = intercept + slope * momentum[t-126]
            actual = gross[t+1] - 1
            losses.append((actual-forecast)**2 - (actual-y.mean())**2)
        d = np.array(losses)
        u = d - d.mean()
        variance = u @ u + 2 * sum((1-j/6)*(u[j:] @ u[:-j]) for j in range(1, 6))
        radius = NormalDist().inv_cdf(.975) * np.sqrt(variance) / len(d)
        record = saved[symbol]
        if (record["origins"], record["first"], record["last"]) != (
                len(d), frame.date.iloc[631], frame.date.iloc[-3]):
            raise ValueError(symbol + " origin mismatch")
        np.testing.assert_allclose(
            [record["excess_mse"], *record["hac95"], record["iid_beta11_win_mean"]],
            [d.mean(), d.mean()-radius, d.mean()+radius, (1+(d < 0).sum())/(2+len(d))],
            rtol=1e-10, atol=1e-14)
        print(symbol, len(d), "origins matched; lower squared error on", int((d < 0).sum()))


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
