"""Synthetic lock boundary only. No market records or R dependency."""

import hashlib
import json

import pytest

from validation.review_ledger import ACTIONS, records


def test_ledger_never_exports_changed_or_unlocked_record(tmp_path):
    assumption = "a" * 64
    case = {
        "issue": "hypothetical", "benchmark": "index", "as_of": "2020-01-03",
        "assumptions_source": assumption, "current": {"hypothetical": 0.1, "index": 0},
        "stress": {"gap": {}, "illiquidity": {}},
    }
    record = {
        "action": "NO_ACTION", "execution_allowed": False, "as_of": case["as_of"],
        "alternatives": {key: {} for key in ACTIONS},
    }
    body = json.dumps({"case": case, "record": record}).encode()
    origin = tmp_path / "origin-001.json"
    origin.write_bytes(body)
    lock = {
        "origins": 1, "action": "NO_ACTION", "policy_sha256": assumption,
        "records": {origin.name: hashlib.sha256(body).hexdigest()},
    }
    (tmp_path / "lock.json").write_text(json.dumps(lock))
    (tmp_path / "origin-002.json").write_bytes(b"outside the lock")
    assert list(records(tmp_path)) == [(1, case, record)]
    origin.write_bytes(body + b" ")
    with pytest.raises(ValueError, match="unsealed"):
        list(records(tmp_path))
