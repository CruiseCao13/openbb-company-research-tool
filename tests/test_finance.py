"""Synthetic fixtures, independent of network and private snapshot."""
import unittest
import pandas as pd
from research.finance import total_wealth, risk, tail_loss, wacc, dcf, scenarios, veto


class FinanceTests(unittest.TestCase):
    def test_split_and_dividend(self):
        f = pd.DataFrame(dict(close=[100, 50, 55], dividend=[0, 1, 0], split_ratio=[0, 2, 0]))
        self.assertAlmostEqual(total_wealth(f, basis="raw").iloc[-1], 1.122)
        f.loc[0, "close"] = 50
        self.assertAlmostEqual(total_wealth(f, basis="split_adjusted").iloc[-1], 1.122)
        for x in [None, -1, float("inf"), True]:
            with self.assertRaises(ValueError):
                total_wealth(f.assign(dividend=[0, x, 0]), basis="raw")

    def test_losses(self):
        self.assertEqual(tail_loss([-.2, -.1] + [0.] * 28), (.1, 1/6))
        self.assertEqual(tail_loss([-.2, -.1] + [0.] * 18), (.1, .2))
        f = pd.DataFrame({"x": [100, 110, 99]})
        a = risk(f, f.index)["assets"]["x"]
        for k, v in dict(max_drawdown=-.1, sharpe=0, sortino=0, variance_daily=.02).items():
            self.assertAlmostEqual(a[k], v)
        with self.assertRaises(ValueError):
            risk(f, pd.RangeIndex(4))

    def test_perpetuity_and_seed(self):
        self.assertAlmostEqual(wacc(.1, .05, .4, .25), .075)
        self.assertAlmostEqual(dcf(10, 0, .1, 0)[0], 100)
        self.assertAlmostEqual(dcf(10, .02, .1, .02)[0], 127.5)
        with self.assertRaises(ValueError):
            dcf(10, .05, .03, .03)
        self.assertEqual(scenarios(10, .2)[0], scenarios(10, .2)[0])

    def test_no_bypass(self):
        out = veto([.6, .6], .04, evidence=True, model=True, liquidity=None, opportunity=False)
        self.assertEqual(out["action"], "NO_ACTION")
        self.assertTrue({"weight_limits", "tail_risk", "liquidity", "opportunity_cost"} <= set(out["blockers"]))


class FoldTests(unittest.TestCase):
    def test_no_future_labels(self):
        from research.experiments.momentum_probe import folds
        path = pd.Series(range(1, 701), dtype=float)
        train, test = next(folds(path))
        self.assertEqual(len(train), 504)
        self.assertEqual(train.index[-1]+2, test.name)
        path.iloc[test.name+1:] *= 3
        changed, after = next(folds(path))
        pd.testing.assert_frame_equal(train, changed)
        self.assertEqual(test.signal, after.signal)
