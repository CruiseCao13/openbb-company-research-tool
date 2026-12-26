"""Synthetic offline tests for complete returned history, never market evidence."""
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "validation" / "provider_compat"))
from test_provider_provenance import fake_yfinance
import provider_common as bridge
import akshare_provider as cn
from history_contract import history_errors


class HistoryContractTests(unittest.TestCase):
    def test_five_year_response_is_not_locally_truncated(self):
        dates = pd.bdate_range("2020-01-01", periods=1250)
        frame = pd.DataFrame({
            "Close": [200.] + [100.] * 1249,
            "Volume": 100, "Open": [200.] + [101.] * 1249,
            "High": [203.] + [103.] * 1249, "Low": 99,
            "Adj Close": 98, "Dividends": 0., "Stock Splits": 0.,
        }, index=dates)
        frame.iloc[10, frame.columns.get_loc("Dividends")] = 0.5
        frame.iloc[20, frame.columns.get_loc("Stock Splits")] = 2.
        fake = fake_yfinance(frame)
        ticker = fake.Ticker("TEST")
        with patch.object(ticker, "history", return_value=frame) as history, patch.dict(sys.modules, {"yfinance": fake}):
            payload = bridge.fetch_yfinance("TEST", "US", "yfinance")
        history.assert_called_once_with(period="5y", auto_adjust=False, actions=True, keepna=True)
        self.assertEqual(payload["provider_status"], "PASS")
        rows = payload["price_history"]
        self.assertEqual(len(rows), 1250)
        self.assertEqual(rows[0]["close"], 200.)
        self.assertEqual(rows[-1]["close"], 100.)
        self.assertEqual(rows[10]["dividend"], 0.5)
        self.assertEqual(rows[20]["split_ratio"], 2.)
        self.assertEqual(rows[0]["adjusted_close"], 98.)
        scope = payload["metadata"]["price_history_scope"]
        self.assertEqual(scope["returned_count"], 1250)
        self.assertEqual(scope["first_date"], str(dates[0].date()))
        self.assertEqual(scope["last_date"], str(dates[-1].date()))
        self.assertFalse(scope["calendar_verified"])
        self.assertFalse(scope["adjustment_verified"])
        json.dumps(payload, allow_nan=False)

    def test_invalid_price_is_retained_and_payload_fails(self):
        frame = pd.DataFrame({"Close": [100, float("nan"), 110]}, index=pd.date_range("2025-01-01", periods=3))
        with patch.dict(sys.modules, {"yfinance": fake_yfinance(frame)}):
            payload = bridge.fetch_yfinance("TEST", "US", "auto")
        self.assertEqual(len(payload["price_history"]), 3)
        self.assertIsNone(payload["price_history"][1]["close"])
        self.assertEqual(payload["provider_status"], "PROVIDER_ERROR")
        self.assertFalse(payload["data_coverage"]["price_history"])

    def test_order_and_invalid_close_are_detected(self):
        for dates, expected in [
            (["2025-01-01", "2025-01-01"], "price_history_duplicate_or_unordered_date"),
            (["2025-01-02", "2025-01-01"], "price_history_duplicate_or_unordered_date"),
            (["2025-02-30", "2025-03-01"], "price_history_invalid_date"),
        ]:
            with self.subTest(dates=dates):
                self.assertIn(expected, history_errors([{"date": d, "close": 100} for d in dates]))
        for bad in (0, -1, None, True, float("inf")):
            self.assertIn("price_history_invalid_close", history_errors([{"date": "2025-01-01", "close": bad}]))

    def test_one_row_and_boolean_close_fail_provider_gate(self):
        for values in ([100.], [True, 100.]):
            frame = pd.DataFrame({"Close": values}, index=pd.date_range("2025-01-01", periods=len(values)))
            with self.subTest(values=values), patch.dict(sys.modules, {"yfinance": fake_yfinance(frame)}):
                payload = bridge.fetch_yfinance("TEST", "US", "auto")
                self.assertEqual(payload["provider_status"], "PROVIDER_ERROR")
                self.assertFalse(payload["data_coverage"]["price_history"])
        self.assertIsNone(bridge._finite_number(True))
        self.assertIsNone(cn._num(True))

    def test_invalid_ohlcv_and_impossible_dates_fail(self):
        rows = [
            {"date": "2025-01-01", "close": 100., "high": 50., "low": 150., "volume": -2.},
            {"date": "2025-01-02", "close": 102.},
        ]
        self.assertIn("price_history_invalid_volume", history_errors(rows))
        rows[0]["volume"] = 2.
        self.assertIn("price_history_invalid_ohlc", history_errors(rows))
        rows[0] = {"date": "2025-01-01", "close": 100., "open": 101., "high": 100., "low": 99.}
        self.assertIn("price_history_invalid_ohlc", history_errors(rows))
        rows[0] = {"date": "2025-02-30", "close": 100.}
        self.assertIn("price_history_invalid_date", history_errors(rows))

    def test_short_or_invalid_sina_attempts_eastmoney_without_mixing(self):
        dates = pd.bdate_range("2020-01-01", periods=1200)
        east = {"data": {"klines": [f"{d.date()},99,100,101,98,10" for d in dates]}}
        for sina in ([{"day": "2025-01-02", "close": "10"}],
                     [{"day": "2025-01-02", "close": "-10"}, {"day": "2025-01-03", "close": "10"}],
                     [{"day": "2025-01-02", "close": "10"}, {"day": "2025-01-03", "close": "11"}]):
            with self.subTest(sina=sina):
                payload = cn._base_payload("000001.SZ", "eastmoney_public")
                with patch.object(cn, "_fetch_json", side_effect=[sina, east]):
                    cn._fetch_price_history(payload, "000001.SZ")
                self.assertEqual(len(payload["price_history"]), 1200)
                self.assertEqual(payload["price_history"][0]["close"], 100.)
                self.assertEqual(payload["metadata"]["dataset_sources"]["price_history"]["provider"], "eastmoney_public")
                self.assertTrue(any("sina_price_candidate" in w for w in payload["metadata"]["data_quality_warnings"]))

    def test_short_valid_sina_retained_if_alternate_unavailable(self):
        sina = [{"day": "2025-01-02", "close": "10"}, {"day": "2025-01-03", "close": "11"}]
        payload = cn._base_payload("000001.SZ", "eastmoney_public")
        with patch.object(cn, "_fetch_json", side_effect=[sina, RuntimeError("offline")]), patch.object(cn, "_fetch_jsonp", side_effect=RuntimeError("offline")):
            cn._fetch_price_history(payload, "000001.SZ")
        self.assertEqual(len(payload["price_history"]), 2)
        self.assertFalse(payload["metadata"]["price_history_scope"]["calendar_verified"])
        self.assertTrue(any("short_observed_window" in w for w in payload["metadata"]["data_quality_warnings"]))

    def test_sina_response_is_not_locally_truncated(self):
        dates = pd.bdate_range("2020-01-01", periods=1250)
        rows = [{"day": str(d.date()), "close": "100", "open": "99", "high": "101", "low": "98", "volume": "10"} for d in dates]
        payload = cn._base_payload("000001.SZ", "eastmoney_public")
        with patch.object(cn, "_fetch_json", return_value=rows) as fetch:
            cn._fetch_price_history_sina(payload, "000001.SZ")
        self.assertIn("datalen=1500", fetch.call_args.args[0])
        self.assertEqual(len(payload["price_history"]), 1250)
        self.assertEqual(payload["metadata"]["price_history_scope"]["returned_count"], 1250)
        self.assertFalse(payload["metadata"]["price_history_scope"]["calendar_verified"])

    def test_eastmoney_fallback_preserves_long_history_and_field_order(self):
        dates = pd.bdate_range("2020-01-01", periods=600)
        rows = [f"{d.date()},99,100,101,98,10" for d in dates]
        payload = cn._base_payload("000001.SZ", "eastmoney_public")
        with patch.object(cn, "_fetch_price_history_sina"), patch.object(cn, "_fetch_json", return_value={"data": {"klines": rows}}):
            cn._fetch_price_history(payload, "000001.SZ")
        self.assertEqual(len(payload["price_history"]), 600)
        self.assertEqual(payload["price_history"][0]["volume"], 10)
        self.assertEqual(payload["price_history"][0]["high"], 101)
        self.assertEqual(payload["metadata"]["price_history_scope"]["price_basis"], "provider_qfq_close_unverified")

    def test_akshare_package_helper_does_not_slice(self):
        dates = pd.bdate_range("2020-01-01", periods=600)
        frame = pd.DataFrame({"日期": dates, "收盘": 100, "成交量": 10}, index=range(600))
        fake = SimpleNamespace(stock_zh_a_hist=lambda **kwargs: frame)
        payload = cn._base_payload("000001.SZ", "akshare_package")
        self.assertTrue(cn._fetch_price_history_akshare(payload, "000001.SZ", fake))
        self.assertEqual(len(payload["price_history"]), 600)
        self.assertEqual(payload["metadata"]["price_history_scope"]["returned_count"], 600)


if __name__ == "__main__":
    unittest.main()
