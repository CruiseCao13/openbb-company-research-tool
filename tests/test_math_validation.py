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


class PriceContractTests(unittest.TestCase):
    def test_rolling_invalid_interior_prices(self):
        for bad in (0.0, -5.0, float("inf"), float("nan")):
            with self.subTest(bad=bad):
                self.assertTrue(math.isnan(tool.rolling_return(pd.Series([100.0, bad, 121.0]), 2)))

    def test_rolling_validation_is_limited_to_required_price_window(self):
        self.assertAlmostEqual(tool.rolling_return(pd.Series([float("nan"), 100.0, 110.0, 121.0]), 2), 0.21)

    def test_both_reject_duplicate_or_reversed_index(self):
        for index in ([0, 0, 1], [2, 1, 0], [0, float("nan"), 2]):
            prices = pd.Series([100.0, 90.0, 95.0], index=index)
            self.assertTrue(math.isnan(tool.rolling_return(prices, 2)))
            self.assertTrue(math.isnan(tool.sortino_ratio(prices)))

    def test_rolling_requires_exact_calendar_when_supplied(self):
        expected = pd.to_datetime(["2026-01-02", "2026-01-05", "2026-01-06"])
        prices = pd.Series([100.0, 90.0, 95.0], index=expected)
        self.assertAlmostEqual(tool.rolling_return(prices, 2, expected_index=expected), -0.05)
        self.assertTrue(math.isnan(tool.rolling_return(prices, 2, expected_index=expected + pd.Timedelta(days=1))))

    def test_sortino_dated_data_requires_verified_schedule(self):
        prices = pd.Series([100.0, 90.0, 95.0], index=pd.to_datetime(["2026-01-02", "2026-01-05", "2026-03-05"]))
        self.assertTrue(math.isnan(tool.sortino_ratio(prices)))

    def test_sortino_accepts_verified_weekend_gap_but_not_missing_session(self):
        expected = pd.to_datetime(["2026-01-02", "2026-01-05", "2026-01-06"])
        prices = pd.Series([100.0, 90.0, 95.0], index=expected)
        result = tool.sortino_ratio(prices, annualization_days=1, expected_index=expected)
        self.assertAlmostEqual(result, (-0.1 + (95/90-1))/2 / math.sqrt(0.01/2))
        self.assertTrue(math.isnan(tool.sortino_ratio(prices.iloc[[0, 2]], expected_index=expected)))

    def test_sortino_missing_positional_observation_or_value(self):
        self.assertTrue(math.isnan(tool.sortino_ratio(pd.Series([100.0, 90.0, 95.0], index=[0, 1, 3]))))
        self.assertTrue(math.isnan(tool.sortino_ratio(pd.Series([100.0, float("nan"), 90.0]))))

    def test_reject_invalid_period_parameters(self):
        for bad in (True, 1.5, float("inf"), float("nan"), -1, 10**100):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    tool.rolling_return(pd.Series([100.0, 90.0]), bad)
                with self.assertRaises(ValueError):
                    tool.sortino_ratio(pd.Series([100.0, 90.0]), annualization_days=bad)

    def test_overflow_does_not_escape_as_infinity(self):
        prices = pd.Series([1e-300, 1e300, 1e299])
        self.assertTrue(math.isnan(tool.rolling_return(prices, 1, expected_index=pd.RangeIndex(0, 4))))
        self.assertTrue(math.isnan(tool.rolling_return(prices, 2)))
        self.assertTrue(math.isnan(tool.sortino_ratio(prices)))

    def test_sortino_extreme_finite_returns_are_scaled(self):
        prices = pd.Series([1e-150, 1e150, 1e149])
        # One huge positive return and one loss; the finite result must not
        # be reported as zero, infinity, or undefined due to raw squaring.
        result = tool.sortino_ratio(prices, annualization_days=1)
        self.assertTrue(math.isfinite(result))
        self.assertAlmostEqual(result / 1e300, 0.5 / math.sqrt(0.81/2))

    def test_non_numeric_prices_are_not_coerced(self):
        for prices in (pd.Series(["100", "90"]), pd.Series([True, False]), pd.Series([100+0j, 90+0j])):
            self.assertTrue(math.isnan(tool.rolling_return(prices, 1)))
            self.assertTrue(math.isnan(tool.sortino_ratio(prices)))


if __name__ == "__main__":
    unittest.main()
