"""Offline tests for the report-independent, deny-by-default research gate."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from research.decision_gate import assess_snapshot, UNIMPLEMENTED_GATES


def observed():
    return {
        "sessions": {"structure_valid": True, "calendar_coverage_verified": True},
        "same_upstream_check": {"matched": True, "same_upstream": True},
        "issuer_event_checks": [{"matched": True}],
        "sec": {"selected_fact_rows": 1, "original_10k_captured": True},
    }


class DecisionGateTests(unittest.TestCase):
    def evaluate(self, item):
        result = assess_snapshot({"TEST": item}, symbols=["TEST"],
                                 manifest_sha256="a" * 64, validation_sha256="b" * 64)
        self.assertFalse(result["live_trading_allowed"])
        self.assertFalse(result["execution_allowed"])
        self.assertFalse(result["research_ready"])
        self.assertEqual(result["manifest_sha256"], "a" * 64)
        decision = result["symbols"]["TEST"]
        self.assertEqual(decision["status"], "BLOCKED")
        self.assertEqual(decision["action"], "NO_ACTION")
        self.assertFalse(decision["execution_allowed"])
        return decision

    def test_partial_evidence_never_unlocks_execution(self):
        result = self.evaluate(observed())
        self.assertTrue(all(v == "PASS" for v in result["checks"].values()))
        self.assertEqual(result["blockers"], list(UNIMPLEMENTED_GATES))

    def test_self_reported_success_cannot_override_policy(self):
        item = observed()
        item.update(independently_verified=True, research_ready=True, execution_allowed=True)
        self.assertIn("independent_quote_reconciliation", self.evaluate(item)["blockers"])

    def test_absent_or_malformed_evidence_fails_closed(self):
        for item in (None, [], {}, {"sessions": "PASS", "issuer_event_checks": [None]}):
            with self.subTest(item=item):
                result = self.evaluate(item)
                self.assertTrue(all(v == "NOT_VERIFIED" for v in result["checks"].values()))

    def test_failed_checks_are_recorded(self):
        item = observed()
        item["sessions"]["calendar_coverage_verified"] = False
        item["issuer_event_checks"].append({"matched": False})
        item["sec"]["selected_fact_rows"] = True
        result = self.evaluate(item)
        for key in ("library_calendar_coverage", "selected_corporate_action_spot_checks", "selected_sec_facts"):
            self.assertIn(key, result["blockers"])

    def test_error_overrides_partial_success(self):
        item = observed()
        item["price_error"] = "capture failed"
        item["sec_error"] = "filing unavailable"
        self.assertTrue(all(v == "NOT_VERIFIED" for v in self.evaluate(item)["checks"].values()))

    def test_missing_symbol_is_blocked(self):
        result = assess_snapshot({}, symbols=["MISSING"],
                                 manifest_sha256="a" * 64, validation_sha256="b" * 64)
        self.assertEqual(result["symbols"]["MISSING"]["action"], "NO_ACTION")


if __name__ == "__main__":
    unittest.main()
