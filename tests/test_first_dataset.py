"""Offline regression checks; the optional calendar integration uses its real library."""
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import json

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "providers"))
sys.path.insert(0, str(ROOT / "research" / "experiments"))
import akshare_provider as cn
from history_contract import history_errors
from calendar_validation import audit_sessions
import first_us_dataset as study


class DatasetTests(unittest.TestCase):
    def test_null_row_returns_error(self):
        self.assertIn("price_history_invalid_record", history_errors([None, {"date": "2025-01-01", "close": 100.0}]))

    def test_stale_large_candidate_does_not_prevent_recent_fallback(self):
        # Today's relative dates ensure the freshness heuristic remains deterministic.
        today = datetime.now(timezone.utc).date()
        old = [{"day": str(today - timedelta(days=8000-i)), "close": "10"} for i in range(1000)]
        recent = {"data": {"klines": [f"{today-timedelta(days=3)},99,100,101,98,10",
                                      f"{today-timedelta(days=2)},99,100,101,98,10"]}}
        payload = cn._base_payload("000001.SZ", "eastmoney_public")
        with patch.object(cn, "_fetch_json", side_effect=[old, recent]) as fetch:
            cn._fetch_price_history(payload, "000001.SZ")
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(len(payload["price_history"]), 2)
        self.assertEqual(payload["metadata"]["dataset_sources"]["price_history"]["provider"], "eastmoney_public")

    @unittest.skipUnless(importlib.util.find_spec("exchange_calendars"), "optional research calendar dependency")
    def test_exchange_calendar_detects_missing_session_and_extra_holiday(self):
        rows = [{"date": "2024-12-23", "close": 100.0}, {"date": "2024-12-24", "close": 101.0},
                {"date": "2024-12-26", "close": 102.0}]
        result = audit_sessions(rows, "2024-12-23", "2024-12-26", "XNAS")
        self.assertTrue(result["calendar_coverage_verified"])
        result = audit_sessions([rows[0], {"date": "2024-12-25", "close": 100.0}, rows[2]],
                                "2024-12-23", "2024-12-26", "XNAS")
        self.assertFalse(result["calendar_coverage_verified"])
        self.assertEqual(result["missing_sessions"], ["2024-12-24"])
        self.assertEqual(result["unexpected_sessions"], ["2024-12-25"])

    @unittest.skipUnless(importlib.util.find_spec("exchange_calendars"), "optional research calendar dependency")
    def test_special_mourning_closure_is_not_counted(self):
        rows = [{"date": "2025-01-08", "close": 100.0}, {"date": "2025-01-10", "close": 101.0}]
        result = audit_sessions(rows, "2025-01-08", "2025-01-10", "XNYS")
        self.assertTrue(result["calendar_coverage_verified"])
        self.assertEqual(result["expected_count"], 2)

    def test_sec_filter_uses_acceptance_not_period_end(self):
        submissions = {"cik": "320193", "filings": {"recent": {
            "accessionNumber": ["old", "future"], "acceptanceDateTime": ["2024-10-01T12:00:00Z", "2025-01-02T12:00:00Z"],
            "filingDate": ["2024-10-01", "2025-01-02"], "form": ["10-K", "10-K"], "primaryDocument": ["old.htm", "future.htm"]}}}
        available = study.filings_before(submissions, "0000320193")
        self.assertEqual(set(available), {"old"})
        facts = {"cik": 320193, "facts": {"us-gaap": {"Assets": {"units": {"USD": [
            {"accn": "old", "filed": "2024-10-01", "end": "2024-09-30", "val": 10},
            {"accn": "future", "filed": "2025-01-02", "end": "2024-09-30", "val": 99}]}}}}}
        rows, excluded = study.point_in_time_facts(facts, available, "0000320193")
        self.assertEqual([row["value"] for row in rows], [10])
        self.assertEqual(excluded, 1)

    def test_incomplete_replay_emits_blocked_decision_gate(self):
        from hashlib import sha256
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            (out / "manifest.json").write_text(json.dumps({"sources": {}, "versions": {}}))
            study.replay(out)
            gate = json.loads((out / "decision_gate.json").read_text())
            self.assertFalse(gate["execution_allowed"])
            self.assertEqual(gate["validation_sha256"], sha256((out / "validation.json").read_bytes()).hexdigest())
            self.assertEqual(set(gate["symbols"]), set(study.COMPANIES))
            for result in gate["symbols"].values():
                self.assertEqual(result["action"], "NO_ACTION")
                self.assertIn("observed_structure", result["blockers"])

    def test_replay_rejects_modified_source_before_processing(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            (out / "sample.json").write_text("changed")
            (out / "manifest.json").write_text(json.dumps({"sources": {"sample.json": {"sha256": "incorrect"}}}))
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                study.replay(out)


if __name__ == "__main__":
    unittest.main()

