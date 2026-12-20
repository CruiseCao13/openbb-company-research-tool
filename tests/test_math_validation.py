"""Hand-calculable synthetic regression fixtures; no live market calls."""
import math
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import company_research_tool as tool


class MathValidationTests(unittest.TestCase):
    def test_two_intervals_not_two_prices(self):
        prices = pd.Series([100.0, 110.0, 121.0])
        self.assertAlmostEqual(tool.rolling_return(prices, 2), 0.21)
        self.assertAlmostEqual(tool.rolling_return(prices, 1), 0.10)

    def test_rolling_insufficient_observations(self):
        self.assertTrue(math.isnan(tool.rolling_return(pd.Series([100.0, 110.0]), 2)))

    def test_rolling_invalid_window_and_price(self):
        with self.assertRaises(ValueError):
            tool.rolling_return(pd.Series([100.0, 110.0]), 0)
        self.assertTrue(math.isnan(tool.rolling_return(pd.Series([0.0, 110.0]), 1)))
        self.assertTrue(math.isnan(tool.rolling_return(pd.Series([100.0, float("inf")]), 1)))

    def test_sortino_constant_losses_have_nonzero_downside(self):
        prices = pd.Series([100.0, 90.0, 81.0, 72.9])
        self.assertAlmostEqual(tool.sortino_ratio(prices, annualization_days=1), -1.0)

    def test_sortino_includes_nonshortfall_observations_in_denominator(self):
        # Returns +10%, -20%; mean=-5%; downside=sqrt((0+.04)/2).
        prices = pd.Series([100.0, 110.0, 88.0])
        self.assertAlmostEqual(tool.sortino_ratio(prices, annualization_days=1), -0.05 / math.sqrt(0.02))

    def test_sortino_positive_target_counts_small_positive_returns(self):
        # Annualization=1 and target=5%; +2% and +8% => excess -3%, +3%.
        prices = pd.Series([100.0, 102.0, 110.16])
        self.assertAlmostEqual(tool.sortino_ratio(prices, risk_free_rate=0.05, annualization_days=1), 0.0, places=12)

    def test_sortino_annual_target_conversion(self):
        # Annual effective target 21% converts to 10% per period at 2 periods/year.
        # Returns +0% and +20%; mean excess=0%, downside remains positive.
        prices = pd.Series([100.0, 100.0, 120.0])
        self.assertAlmostEqual(tool.sortino_ratio(prices, risk_free_rate=0.21, annualization_days=2), 0.0, places=12)

    def test_sortino_zero_denominator_is_undefined(self):
        self.assertTrue(math.isnan(tool.sortino_ratio(pd.Series([100.0, 110.0, 121.0]))))

    def test_sortino_invalid_input(self):
        with self.assertRaises(ValueError):
            tool.sortino_ratio(pd.Series([100.0, 90.0]), annualization_days=0)
        with self.assertRaises(ValueError):
            tool.sortino_ratio(pd.Series([100.0, 90.0]), risk_free_rate=-1)
        self.assertTrue(math.isnan(tool.sortino_ratio(pd.Series([0.0, 90.0]))))
        self.assertTrue(math.isnan(tool.sortino_ratio(pd.Series([100.0]))))


if __name__ == "__main__":
    unittest.main()
