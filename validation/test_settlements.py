"""Synthetic fixtures only. The production audit separately checks SEC bytes."""

from dataclasses import replace
from datetime import date

import pytest
from research.panel.settlements import Mark, gross_exit_return, load_sources

D = date(2013, 10, 28)
T = {
    "kind": "cash",
    "security_id": "test-old",
    "effective": "2013-10-29",
    "cash_usd": "13.75",
    "special_usd": "0.13",
    "record_day": D.isoformat(),
}
M = Mark("test-old", D, 10, "b" * 64, True, True, True)


def test_special_dividend_separate():
    assert gross_exit_return(T, D, M) == pytest.approx(0.388)
    assert gross_exit_return(T, D, replace(M, special_entitled=False)) == pytest.approx(
        0.375
    )
    assert gross_exit_return(T, D, replace(M, special_entitled=None)) is None
    assert gross_exit_return(dict(T, record_day="2013-10-25"), D, M) is None


def test_old_common_only():
    for bad in [
        None,
        replace(M, old_security_id="test-new"),
        replace(M, day=date(2013, 10, 25)),
        replace(M, verified_identity_price_units=False),
        replace(M, verified_eligible_and_actions_reconciled=False),
        replace(M, source_sha256=""),
        replace(M, raw_usd_close=0),
        replace(M, raw_usd_close=float("nan")),
    ]:
        assert gross_exit_return(T, D, bad) is None
    assert gross_exit_return(T, None, M) is None
    assert gross_exit_return(dict(T, effective=D.isoformat()), D, M) is None


def test_unknown_and_non_cash_not_zero():
    for kind in [
        "stock_fractional_cash",
        "stock_warrants_or_rights",
        "cancelled_terms_unknown",
        "plan_only",
    ]:
        assert gross_exit_return(dict(T, kind=kind), D, M) is None
    zero = dict(T, cash_usd="0", special_usd="")
    assert gross_exit_return(zero, D, M) is None
    explicit = dict(zero, kind="no_distribution")
    assert gross_exit_return(explicit, D, M) == -1
    assert gross_exit_return(explicit, D, None) is None


def test_edited_metadata_blocked(tmp_path):
    path = tmp_path / "metadata.csv"
    path.write_text("corrupted")
    with pytest.raises(ValueError, match="review"):
        load_sources(path, tmp_path)
