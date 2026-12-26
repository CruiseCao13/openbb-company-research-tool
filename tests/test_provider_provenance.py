"""Offline synthetic provider-route tests; no network access."""
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "validation" / "provider_compat"))
import provider_common as bridge
import akshare_provider as cn


def fake_yfinance(prices=None):
    if prices is None:
        prices = pd.DataFrame({"Close": [100.0, 101.0], "Volume": [10.0, 12.0]},
                              index=pd.date_range("2026-01-02", periods=2))
    ticker = SimpleNamespace(
        get_info=lambda: {"longName": "Synthetic fixture", "currency": "USD", "marketCap": 1000},
        history=lambda **kwargs: prices,
        financials=pd.DataFrame(), balance_sheet=pd.DataFrame(), cashflow=pd.DataFrame(),
    )
    return SimpleNamespace(Ticker=lambda symbol: ticker, __version__="synthetic-test")


class ProvenanceTests(unittest.TestCase):
    def test_explicit_openbb_routes_to_truthful_yfinance(self):
        with patch.dict(sys.modules, {"yfinance": fake_yfinance()}):
            payload = bridge.fetch_yfinance("TEST", "US", "openbb")
        p = payload["metadata"]["provenance"]
        self.assertEqual(payload["provider"], "yfinance")
        self.assertEqual(payload["metadata"]["source"], "yfinance")
        self.assertEqual(p["requested_provider"], "openbb")
        self.assertEqual(p["actual_providers"], ["yfinance"])
        self.assertTrue(p["fallback_used"])
        self.assertEqual(p["attempts"][0]["status"], "NOT_IMPLEMENTED")
        self.assertEqual(p["dataset_sources"]["price_history"]["package_version"], "synthetic-test")
        self.assertEqual(p["retrieved_at"], payload["fetched_at"])
        self.assertFalse(payload["metadata"]["mock"])

    def test_auto_and_explicit_yfinance_are_not_openbb_fallbacks(self):
        for requested in ("auto", "yfinance"):
            with patch.dict(sys.modules, {"yfinance": fake_yfinance()}):
                payload = bridge.fetch_yfinance("TEST", "US", requested)
            p = payload["metadata"]["provenance"]
            self.assertEqual(p["requested_provider"], requested)
            self.assertFalse(p["fallback_used"])
            self.assertEqual(p["actual_providers"], ["yfinance"])

    def test_unknown_us_provider_never_calls_yfinance(self):
        with patch.dict(sys.modules, {"yfinance": None}):
            payload = bridge.fetch_yfinance("TEST", "US", "invalid")
        self.assertEqual(payload["error"]["error_type"], "UnsupportedProvider")
        self.assertEqual(payload["metadata"]["provenance"]["actual_providers"], [])

    def test_unavailable_yfinance_never_claims_success(self):
        with patch.dict(sys.modules, {"yfinance": None}):
            payload = bridge.fetch_yfinance("TEST", "US", "openbb")
        p = payload["metadata"]["provenance"]
        self.assertEqual(payload["provider_status"], "PROVIDER_ERROR")
        self.assertEqual(p["actual_providers"], [])
        self.assertEqual(p["attempts"][-1]["status"], "FAILED")

    def test_empty_price_history_cannot_pass(self):
        with patch.dict(sys.modules, {"yfinance": fake_yfinance(pd.DataFrame())}):
            payload = bridge.fetch_yfinance("TEST", "US", "yfinance")
        self.assertEqual(payload["provider_status"], "PROVIDER_ERROR")
        self.assertNotIn("price_history", payload["metadata"]["provenance"]["dataset_sources"])

    def test_nonfinite_values_are_json_safe(self):
        frame = pd.DataFrame({"Close": [100., float("inf")], "Volume": [float("nan"), 20.]},
                             index=pd.date_range("2026-01-02", periods=2))
        with patch.dict(sys.modules, {"yfinance": fake_yfinance(frame)}):
            payload = bridge.fetch_yfinance("TEST", "US", "auto")
        self.assertIsNone(payload["price_history"][1]["close"])
        self.assertIsNone(payload["price_history"][0]["volume"])
        json.dumps(payload, allow_nan=False)

    def test_cn_sources_can_differ_by_dataset(self):
        payload = cn._base_payload("000001.SZ", "eastmoney_public")
        with patch.object(cn, "_fetch_json", return_value=[{"day": "2026-01-02", "close": "10", "volume": "20"}, {"day": "2026-01-05", "close": "11", "volume": "20"}]):
            cn._fetch_price_history_sina(payload, "000001.SZ")
        cn.record_source(payload, "income_statement", "eastmoney_public", "NewFinanceAnalysis/ZYZBAjaxNew")
        with patch.object(bridge.importlib, "import_module", return_value=SimpleNamespace(fetch=lambda _: payload)):
            result = bridge.fetch_cn_placeholder("000001.SZ", "CN_A", "auto")
        p = result["metadata"]["provenance"]
        self.assertEqual(p["actual_providers"], ["eastmoney_public", "sina_public"])
        self.assertEqual(p["dataset_sources"]["price_history"]["provider"], "sina_public")
        self.assertTrue(p["fallback_used"])

    def test_cn_missing_provenance_is_not_pass(self):
        payload = cn._base_payload("000001.SZ", "eastmoney_public")
        with patch.object(bridge.importlib, "import_module", return_value=SimpleNamespace(fetch=lambda _: payload)):
            result = bridge.fetch_cn_placeholder("000001.SZ", "CN_A", "auto")
        self.assertEqual(result["provider_status"], "PROVIDER_ERROR")
        self.assertEqual(result["metadata"]["provenance"]["actual_providers"], [])

    def test_unimplemented_cn_adapters_explicitly_fail(self):
        with patch.object(bridge.importlib, "import_module", side_effect=RuntimeError("not enabled")):
            result = bridge.fetch_cn_placeholder("000001.SZ", "CN_A", "tushare")
        p = result["metadata"]["provenance"]
        self.assertEqual(result["provider_status"], "PROVIDER_ERROR")
        self.assertEqual([a["adapter"] for a in p["attempts"]], ["tushare_provider", "baostock_provider"])
        self.assertEqual(p["actual_providers"], [])

