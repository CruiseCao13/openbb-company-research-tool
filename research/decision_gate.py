"""Fail-closed research preflight for EXP-001; never an execution interface.

Evidence checks describe the replay result only. They do not authenticate a vendor
or certify investment merit. A future decision engine must implement and validate
the missing gates before any intent can be eligible for simulated execution.
"""
from collections.abc import Mapping

POLICY_VERSION = "research-preflight-v1"
# These cannot be unlocked by a provider's self-reported PASS or by a supplied JSON flag.
UNIMPLEMENTED_GATES = (
    "independent_quote_reconciliation",
    "complete_corporate_actions_and_total_return",
    "historical_point_in_time_vintage",
    "out_of_sample_strategy_validation",
    "portfolio_and_execution_risk_validation",
    "paper_execution_authorization",
)


def _mapping(value):
    return value if isinstance(value, Mapping) else {}


def assess_snapshot(results, *, symbols, manifest_sha256, validation_sha256):
    """Summarize observed evidence and reject any trading decision.

    Called only after replay checks the captured response checksums and versions.
    These digests bind the output to its inputs; they are not signatures.
    """
    results = _mapping(results)
    decisions = {}
    for symbol in symbols:
        item = _mapping(results.get(symbol))
        sessions = _mapping(item.get("sessions"))
        upstream = _mapping(item.get("same_upstream_check"))
        sec = _mapping(item.get("sec"))
        count = sec.get("selected_fact_rows")
        events = item.get("issuer_event_checks")
        checks = {
            "observed_structure": sessions.get("structure_valid") is True and not item.get("price_error"),
            "library_calendar_coverage": sessions.get("calendar_coverage_verified") is True
                and not item.get("price_error"),
            "same_upstream_consistency": upstream.get("matched") is True
                and upstream.get("same_upstream") is True and not item.get("price_error"),
            "selected_corporate_action_spot_checks": isinstance(events, list) and bool(events)
                and all(_mapping(event).get("matched") is True for event in events)
                and not item.get("price_error"),
            "selected_sec_facts": type(count) is int and count > 0
                and sec.get("original_10k_captured") is True and not item.get("sec_error"),
        }
        blockers = [key for key, passed in checks.items() if not passed]
        blockers.extend(UNIMPLEMENTED_GATES)
        decisions[symbol] = {
            "status": "BLOCKED",
            "action": "NO_ACTION",
            "research_ready": False,
            "execution_allowed": False,
            "checks": {key: "PASS" if passed else "NOT_VERIFIED" for key, passed in checks.items()},
            "blockers": blockers,
        }
    return {
        "policy_version": POLICY_VERSION,
        "scope": "historical_snapshot_preflight_only",
        "manifest_sha256": manifest_sha256,
        "validation_sha256": validation_sha256,
        "research_ready": False,
        "execution_allowed": False,
        "live_trading_allowed": False,
        "symbols": decisions,
        "limitations": [
            "Calendar comparison is against a library, not independent certification.",
            "Yahoo and its SDK are the same upstream.",
            "Selected issuer events and SEC facts do not establish total return or full vintage PIT.",
            "This output is a negative eligibility gate, not an investment recommendation or an order.",
        ],
    }
