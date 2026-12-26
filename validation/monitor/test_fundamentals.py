"""Synthetic issuer, clock, unit and share-basis checks. No vendor inputs."""
from dataclasses import replace
from datetime import date
from fractions import Fraction

import pytest

from research.core import fundamentals as f


D = date.fromisoformat
ASSETS = ("Assets", None, "2024", "FY", "USD", 1000)
PROFIT = ("NetIncomeLoss", "2024-01-01", "2024", "FY", "USD", 80)
COVER = ("2025-01-17", 2024, "FY", "shares", 10)
PRIOR = f._Annual(D("2024-02-01"), D("2023-12-31"), "old", 2023,
                  D("2023-01-01"), 25, 500, 10)


def current(claims=(ASSETS, PROFIT), covers=(COVER,), splits=None):
    return f._annual(D("2025-02-03"), D("2024-12-31"), "new", claims, covers, splits or {})


def sample(*reports, amendments=(), price=20):
    return {"EX": {"filings": reports, "amendments": amendments,
                   "prices": {"2025-02-03": price, "2025-02-04": price, "2025-02-05": price}}}


def test_file_date_and_revision_cutoffs():
    data = sample(PRIOR, current(), amendments=[(D("2025-02-04"), D("2024-12-31"))])
    assert f.features(data, "EX", "2025-02-03", 20)["filed"] == "2024-02-01"
    on = f.features(data, "EX", "2025-02-04", 20)
    assert on["filed"] == "2025-02-03"
    assert on["fundamental"] == pytest.approx(80/1000 - 25/500)
    assert on["valuation"] == pytest.approx(80/(10*20))
    assert not any(f.features(data, "EX", "2025-02-05", 20).values())
    assert not any(f.features(data, "SPY", "2025-02-04", 20).values())


def test_earlier_amendment_invalidates_only_the_annual_comparison():
    data = sample(PRIOR, current(), amendments=[(D("2024-04-15"), PRIOR.end)])
    on = f.features(data, "EX", D("2025-02-04"), 20)
    assert on["fundamental"] is None and on["valuation"] == pytest.approx(.4)


def test_reject_stale_ambiguous_or_missing_instead_of_falling_back():
    stale = sample(current())
    assert f.features(stale, "EX", "2026-03-12", 20)["filed"] is None
    duplicate = replace(current(), accession="other")
    for data in (sample(PRIOR, current([])), sample(PRIOR, current(), duplicate)):
        assert f.features(data, "EX", "2025-02-04", 20)["filed"] is None


@pytest.mark.parametrize("bad", [
    ("Assets", None, "2024", "FY", "EUR", 1000),
    ("Assets", None, "2024", "FY", "USD", 1001),
    ("Assets", None, "2023", "FY", "USD", 1000),
    ("NetIncomeLoss", "2024-01-01", "2024", "Q4", "USD", 80),
    ("NetIncomeLoss", "2024-01-01", "2024", "FY", "USD", float("nan")),
    ("NetIncomeLoss", "2024-01-01", "2024", "FY", "USD", 81),
])
def test_reject_mixed_units_and_ambiguous_claims(bad):
    assert current([ASSETS, PROFIT, bad]).income is None


def test_require_annual_duration_and_consecutive_reporting_periods():
    q4 = ("NetIncomeLoss", "2024-10-01", "2024", "FY", "USD", 15)
    assert current([ASSETS, q4]).income is None
    assert current([ASSETS, PROFIT, q4]).income == 80
    for earlier in (replace(PRIOR, fy=2022), replace(PRIOR, end=D("2023-12-30"))):
        on = f.features(sample(earlier, current()), "EX", "2025-02-04", 20)
        assert on["fundamental"] is None and on["valuation"] is not None


def test_parent_net_income_reconstruction_and_conflict():
    profit = ("ProfitLoss", *PROFIT[1:-1], -70)
    minority = ("NetIncomeLossAttributableToNoncontrollingInterest", *PROFIT[1:-1], 10)
    assert current([ASSETS, profit]).income is None
    assert current([ASSETS, profit, minority]).income == -80
    assert current([ASSETS, profit, minority, PROFIT]).income is None


def test_share_basis_invariant_to_later_split_and_rejects_wrong_close():
    normal = sample(PRIOR, current())
    split = current(splits={D("2024-06-10"): Fraction(7), D("2025-06-10"): Fraction(2)})
    adjusted = sample(PRIOR, split, price=10)
    assert f.features(normal, "EX", "2025-02-04", 20) == f.features(adjusted, "EX", "2025-02-04", 10)
    assert f.features(adjusted, "EX", "2025-02-04", 20)["valuation"] is None
    assert current(splits={D(COVER[0]): Fraction(2)}).shares is None


@pytest.mark.parametrize("covers", [
    [], [COVER, (*COVER[:-1], 11)], [(*COVER[:-1], -1)],
    [("2025-02-05", *COVER[1:])], [(COVER[0], 2023, *COVER[2:])],
    [(COVER[0], 2024, "FY", "USD", 10)],
])
def test_share_errors_leave_fundamental_available(covers):
    on = f.features(sample(PRIOR, current(covers=covers)), "EX", "2025-02-04", 20)
    assert on["fundamental"] is not None and on["valuation"] is None


def test_reject_substituted_files_before_reading():
    bad = {"stock_prices": {"path": "wrong", "sha256": "0"*64}}
    with pytest.raises(ValueError, match="manifest"):
        f._source(".", bad, "stock_prices")
