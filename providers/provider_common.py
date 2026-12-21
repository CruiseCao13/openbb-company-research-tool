#!/usr/bin/env python3
"""Unified v5 provider bridge.

The Rust engine calls this script and reads a stable provider_payload.json.
The script never silently fails: it writes either a valid payload or a payload
with an explicit error object.
"""

from __future__ import annotations

import argparse
import importlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from provider_provenance import finalize_provenance, record_source
from history_contract import history_errors, provider_number, record_history_scope


def _base_payload(ticker: str, market: str, provider: str) -> dict[str, Any]:
    return {
        "schema_version": "v5.0.0",
        "ticker": ticker.upper(),
        "market": market.upper(),
        "provider": provider,
        "provider_status": "PASS",
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "company_profile": {
            "name": ticker.upper(),
            "sector": "",
            "industry": "",
            "description": "",
            "exchange": "",
            "currency": "",
        },
        "price_history": [],
        "income_statement": [],
        "balance_sheet": [],
        "cash_flow": [],
        "valuation_snapshot": {},
        "segments": [],
        "data_coverage": {},
        "missing_fields": [],
        "metadata": {
            "data_quality_warnings": [],
            "source": provider,
            "provider_version": "v5-provider-bridge",
            "package_used": False,
            "mock": False,
            "provider_adapter": provider,
            "provider_limitations": [],
        },
    }


def _error_payload(ticker: str, market: str, provider: str, error_type: str, message: str) -> dict[str, Any]:
    payload = _base_payload(ticker, market, provider)
    payload["provider_status"] = "PROVIDER_ERROR"
    payload["data_coverage"] = {
        "company_profile": False,
        "price_history": False,
        "income_statement": False,
        "balance_sheet": False,
        "cash_flow": False,
    }
    payload["missing_fields"] = [
        "company_profile",
        "price_history",
        "income_statement",
        "balance_sheet",
        "cash_flow",
    ]
    payload["metadata"]["data_quality_warnings"].append(message)
    payload["error"] = {
        "error_type": error_type,
        "error_message": message,
        "stage": "provider_fetch",
    }
    finalize_provenance(payload, provider, [], [], fallback_reason=None)
    return payload


def _finite_number(value: Any) -> float | None:
    return provider_number(value)


def _statement_rows(frame: Any, unit: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if frame is None or getattr(frame, "empty", True):
        return rows
    # yfinance financial frames: index metrics, columns periods.
    for metric in list(frame.index)[:40]:
        for period in list(frame.columns)[:5]:
            value = frame.loc[metric, period]
            parsed = _finite_number(value)
            rows.append({"period": str(period)[:10], "metric": str(metric), "value": parsed, "unit": unit})
    return rows


def fetch_yfinance(ticker: str, market: str, provider: str) -> dict[str, Any]:
    provider = provider.lower()
    if provider not in {"auto", "openbb", "yfinance"}:
        return _error_payload(ticker, market, provider, "UnsupportedProvider", "Provider is not implemented for US equities.")
    fallback_reason = "OpenBB adapter is not implemented; using yfinance" if provider == "openbb" else None
    attempts = ([{"adapter": "openbb", "status": "NOT_IMPLEMENTED"}] if fallback_reason else [])
    try:
        import yfinance as yf
    except Exception as exc:  # pragma: no cover - depends on environment
        payload = _error_payload(ticker, market, "yfinance", "ImportError", f"yfinance unavailable: {exc}")
        finalize_provenance(payload, provider, attempts + [{"adapter": "yfinance", "status": "FAILED"}], [], fallback_reason)
        return payload

    try:
        tk = yf.Ticker(ticker)
        info = {}
        try:
            info = tk.get_info() or {}
        except Exception:
            info = {}
        payload = _base_payload(ticker, market, "yfinance")
        version = getattr(yf, "__version__", None)
        payload["metadata"]["package_used"] = True
        if info:
            record_source(payload, "company_profile", "yfinance", "Ticker.get_info", version)
        if fallback_reason:
            payload["metadata"]["data_quality_warnings"].append(fallback_reason)
        payload["company_profile"] = {
            "name": info.get("longName") or info.get("shortName") or ticker.upper(),
            "sector": info.get("sector") or "",
            "industry": info.get("industry") or "",
            "description": info.get("longBusinessSummary") or "",
            "exchange": info.get("exchange") or "",
            "currency": info.get("currency") or "",
        }
        hist = tk.history(period="5y", auto_adjust=False, actions=True, keepna=True)
        if hist is not None and not hist.empty:
            for date, row in hist.iterrows():
                payload["price_history"].append({
                    "date": str(date.date()),
                    "close": _finite_number(row.get("Close")),
                    "volume": _finite_number(row.get("Volume")),
                    "open": _finite_number(row.get("Open")),
                    "high": _finite_number(row.get("High")),
                    "low": _finite_number(row.get("Low")),
                    "adjusted_close": _finite_number(row.get("Adj Close")),
                    "dividend": _finite_number(row.get("Dividends")),
                    "split_ratio": _finite_number(row.get("Stock Splits")),
                })
        record_history_scope(payload, "5y", "provider_close_auto_adjust_false")
        history_failures = history_errors(payload["price_history"])
        payload["metadata"]["data_quality_warnings"].extend(history_failures)
        if any(row.get("close") is not None and math.isfinite(row["close"]) and row["close"] > 0 for row in payload["price_history"]):
            record_source(payload, "price_history", "yfinance", "Ticker.history(period=5y, auto_adjust=False, actions=True, keepna=True)", version)
        payload["income_statement"] = _statement_rows(getattr(tk, "financials", None), payload["company_profile"]["currency"])
        payload["balance_sheet"] = _statement_rows(getattr(tk, "balance_sheet", None), payload["company_profile"]["currency"])
        payload["cash_flow"] = _statement_rows(getattr(tk, "cashflow", None), payload["company_profile"]["currency"])
        payload["valuation_snapshot"] = {
            "marketCap": info.get("marketCap"),
            "trailingPE": info.get("trailingPE"),
            "forwardPE": info.get("forwardPE"),
            "priceToSalesTrailing12Months": info.get("priceToSalesTrailing12Months"),
            "priceToBook": info.get("priceToBook"),
            "enterpriseToRevenue": info.get("enterpriseToRevenue"),
            "enterpriseToEbitda": info.get("enterpriseToEbitda"),
        }
        payload["valuation_snapshot"] = {key: _finite_number(value) for key, value in payload["valuation_snapshot"].items()}
        for key, interface in (("income_statement", "Ticker.financials"), ("balance_sheet", "Ticker.balance_sheet"), ("cash_flow", "Ticker.cashflow")):
            if any(row["value"] is not None and math.isfinite(row["value"]) for row in payload[key]):
                record_source(payload, key, "yfinance", interface, version)
        if any(value is not None for value in payload["valuation_snapshot"].values()):
            record_source(payload, "valuation_snapshot", "yfinance", "Ticker.get_info", version)
        coverage = {field: field in payload["metadata"].get("dataset_sources", {}) for field in ("company_profile", "price_history", "income_statement", "balance_sheet", "cash_flow")}
        payload["data_coverage"] = coverage
        payload["missing_fields"] = [field for field, present in coverage.items() if not present]
        if not payload["company_profile"]["currency"]:
            payload["metadata"]["data_quality_warnings"].append("currency_missing; no currency inferred")
        if history_failures:
            payload["data_coverage"]["price_history"] = False
            if "price_history" not in payload["missing_fields"]:
                payload["missing_fields"].append("price_history")
            payload["error"] = {"error_type": "ProviderDataGap", "error_message": "; ".join(history_failures), "stage": "provider_fetch"}
            payload["provider_status"] = "PROVIDER_ERROR"
        if not payload["income_statement"]:
            payload["metadata"]["data_quality_warnings"].append("income_statement_missing")
        if not payload["cash_flow"]:
            payload["metadata"]["data_quality_warnings"].append("cash_flow_missing")
        outcome = "FAILED" if payload.get("error") else "SUCCESS"
        finalize_provenance(payload, provider, attempts + [{"adapter": "yfinance", "status": outcome}], [], fallback_reason)
        return payload
    except Exception as exc:
        payload = _error_payload(ticker, market, "yfinance", type(exc).__name__, str(exc))
        finalize_provenance(payload, provider, attempts + [{"adapter": "yfinance", "status": "FAILED"}], [], fallback_reason)
        return payload


def fetch_cn_placeholder(ticker: str, market: str, provider: str) -> dict[str, Any]:
    provider = provider.lower()
    provider_order = {
        "auto": ["akshare_provider", "tushare_provider", "baostock_provider"],
        "akshare": ["akshare_provider", "tushare_provider", "baostock_provider"],
        "tushare": ["tushare_provider", "baostock_provider"],
        "baostock": ["baostock_provider"],
    }.get(provider)
    if provider_order is None:
        return _error_payload(ticker, market, provider, "UnsupportedProvider", "Provider is not implemented for A-share equities.")
    attempts = []
    messages = []
    for module_name in provider_order:
        try:
            module = importlib.import_module(module_name)
            payload = module.fetch(ticker)
            if payload.get("error") or payload.get("provider_status") != "PASS":
                messages.append(module_name + ": returned failed payload")
                attempts.append({"adapter": module_name, "status": "FAILED"})
                continue
            if history_errors(payload["price_history"]):
                messages.append(module_name + ": invalid or insufficient price history")
                attempts.append({"adapter": module_name, "status": "FAILED"})
                continue
            if not payload["metadata"].get("dataset_sources", {}).get("price_history"):
                messages.append(module_name + ": missing explicit price provenance")
                attempts.append({"adapter": module_name, "status": "FAILED"})
                continue
            attempts.append({"adapter": module_name, "status": "SUCCESS"})
            reason = payload["metadata"].get("fallback_reason")
            if len(attempts) > 1:
                reason = "Earlier requested adapters failed; " + (reason or "used next available adapter")
            finalize_provenance(payload, provider, attempts, payload["metadata"].get("adapter_attempts", []), reason)
            return payload
        except Exception as exc:
            messages.append(f"{module_name}: {type(exc).__name__}")
            attempts.append({"adapter": module_name, "status": "FAILED"})
    payload = _error_payload(ticker, market, provider, "ProviderUnavailable",
                             "A-share provider adapter is unavailable. Attempts: " + " | ".join(messages))
    finalize_provenance(payload, provider, attempts, [], None)
    return payload


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ticker", required=True)
    parser.add_argument("--market", default="US")
    parser.add_argument("--provider", default="auto")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    ticker = args.ticker.upper()
    market = args.market.upper()
    if market in {"CN", "CN_A", "A"} or ticker.endswith((".SH", ".SZ")):
        payload = fetch_cn_placeholder(ticker, "CN_A", args.provider)
    else:
        payload = fetch_yfinance(ticker, "US", args.provider)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

