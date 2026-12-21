"""Offline integration fixtures for the shared production drawdown path."""
import json
import math
from datetime import date, timedelta
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "providers"))
import research_math
import company_research_tool as legacy
import chart_provider


def payload_for(values):
    return {
        "ticker": "SYNTHETIC",
        "provider": "synthetic_fixture",
        "price_history": [
            {"date": (date(2020, 1, 1) + timedelta(days=i)).isoformat(), "close": v}
            for i, v in enumerate(values)
        ],
    }


class UnifiedMathTests(unittest.TestCase):
    def test_legacy_uses_canonical_functions(self):
        for name in ("max_drawdown", "rolling_return", "sortino_ratio"):
            self.assertIs(getattr(legacy, name), getattr(research_math, name))

    def test_hand_calculated_drawdown_and_v4_chart_data(self):
        prices = pd.Series([100.0, 120.0, 90.0, 108.0, 150.0])
        expected = [0, 0, -0.25, -0.10, 0]
        self.assertEqual(research_math.max_drawdown(prices), -0.25)
        frame = legacy.build_drawdown_frame(pd.DataFrame({"a": prices, "b": prices}), "a", "b")
        for actual, reference in zip(frame["a"], expected):
            self.assertAlmostEqual(actual, reference)

    def test_invalid_drawdown_inputs(self):
        for invalid in (0, -1, float("nan"), float("inf"), None):
            with self.subTest(invalid=invalid):
                self.assertTrue(math.isnan(research_math.max_drawdown(pd.Series([100, invalid, 90]))))
        for index in ([0, 0, 1], [2, 1, 0]):
            self.assertTrue(math.isnan(research_math.max_drawdown(pd.Series([100, 110, 90], index=index))))

    def test_chart_cli_preserves_pre_crop_peak_and_labels(self):
        # Independent hand calculation: 100 / 200 - 1 = -50%.
        values = [200.0] + [100.0] * 120
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            payload = work / "payload.json"
            payload.write_text(json.dumps(payload_for(values)), encoding="utf-8")
            charts = work / "charts"
            subprocess.run(
                [sys.executable, str(ROOT / "providers/chart_provider.py"),
                 "--payload", str(payload), "--out-dir", str(charts)],
                cwd=work, check=True, capture_output=True, text=True,
            )
            price, drawdown, *_ = json.loads((charts / "chart_manifest.json").read_text())
            self.assertEqual(price["status"], "PASS")
            self.assertNotIn("Benchmark", price["title"])
            self.assertFalse(price["scope"]["benchmark_included"])
            self.assertFalse(drawdown["scope"]["calendar_verified"])
            self.assertEqual(drawdown["scope"]["calculation_observations"], 121)
            self.assertEqual(drawdown["scope"]["display_observations"], 120)
            self.assertEqual(drawdown["max_drawdown"], -0.5)
            self.assertEqual(drawdown["last_drawdown"], -0.5)
            self.assertEqual(drawdown["formula_version"], research_math.DRAWDOWN_FORMULA_VERSION)
            self.assertEqual(legacy.max_drawdown(pd.Series(values)), drawdown["max_drawdown"])
            self.assertTrue((charts / drawdown["file"]).is_file())

    def test_drawdown_plot_receives_full_history_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "payload.json"
            path.write_text(json.dumps(payload_for([200] + [100] * 120)))
            with patch.object(chart_provider, "_save_line_chart") as save:
                chart_provider.generate(path, Path(tmp) / "charts")
            plotted = save.call_args_list[1].args
            self.assertEqual(plotted[4], [-50.0] * 120)

    def test_no_chart_pass_for_invalid_entire_window(self):
        for bad in (0, -1, None, "100", True, float("inf")):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "payload.json"
                path.write_text(json.dumps(payload_for([bad] + [100] * 120)))
                manifest = chart_provider.generate(path, Path(tmp) / "charts")
                self.assertEqual([p["status"] for p in manifest[:2]], ["DATA_GAP", "DATA_GAP"])

    def test_no_chart_pass_for_duplicate_or_reversed_dates(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse), tempfile.TemporaryDirectory() as tmp:
                data = payload_for([100, 110, 90, 95, 99])
                rows = data["price_history"]
                if reverse:
                    rows.reverse()
                else:
                    rows[1]["date"] = rows[0]["date"]
                path = Path(tmp) / "payload.json"
                path.write_text(json.dumps(data))
                manifest = chart_provider.generate(path, Path(tmp) / "charts")
                self.assertEqual([p["status"] for p in manifest[:2]], ["DATA_GAP", "DATA_GAP"])


if __name__ == "__main__":
    unittest.main()


def test_legacy_entry_uses_arithmetic_sharpe_and_names_the_old_ratio():
    dates = pd.to_datetime(["2020-01-02", "2020-07-02", "2021-01-01"])
    prices = pd.Series([100., 120., 108.], index=dates)
    assert math.isclose(legacy.sharpe_ratio(prices, .21, 2), -1/3)
    assert math.isclose(legacy.sharpe_cagr_legacy_v1(prices, .21, 2), (.08-.21)/.3)
    with unittest.TestCase().assertRaises(ValueError):
        legacy.daily_returns(pd.Series([100., float("nan"), 108.], index=dates))
