"""Regression checks for consolidated public entry points."""
import argparse
import json
from pathlib import Path
import pytest
from research import __main__ as cli
from research.core import evidence, finance, math
from research import finance as old_finance, decision_gate as old_gate
from scripts import research_math


def test_legacy_imports_are_canonical():
    assert old_finance.dcf is finance.dcf
    assert old_finance.tail_loss is finance.tail_loss
    assert old_gate.assess_snapshot is evidence.assess_snapshot
    assert research_math.drawdown_path is math.drawdown_path
    assert old_finance.max_drawdown is math.max_drawdown


def test_status_is_published_and_blocked(capsys):
    assert cli.main(["status"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["execution_allowed"] is False
    assert result["action"] == "NO_ACTION"
    assert result["days"] == 502
    assert result["post_rebalance_breach_days"] == 0
    assert result["close_updated_breach_days"] == 248
    assert "independent_quote_reconciliation" in result["blockers"]


def test_private_data_stays_outside_checkout():
    with pytest.raises(argparse.ArgumentTypeError):
        cli.outside_checkout(str(cli.ROOT / "data"))
    with pytest.raises(SystemExit):
        cli.main(["replay", "--snapshot", "/tmp", "--output", "/tmp",
                  "--verify"])
