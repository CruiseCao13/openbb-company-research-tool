"""Synthetic boundary fixtures only. No market evidence or external requests."""

import json

import numpy as np
import pandas as pd
import pytest

from research.statistics import attach_valuations, contracts, evaluate
from research.statistics.interface import h5_context

KEY = ["security_id", "day", "cik", "accession"]


@pytest.fixture
def sample():
    dates = pd.date_range("2014-01-31", "2016-12-31", freq="ME")
    rng = np.random.default_rng(58)
    day = dates[:-1].repeat(40)
    ids = np.tile(np.arange(40), len(dates) - 1)
    n = len(ids)
    table = pd.DataFrame(
        {
            "day": day,
            "cik": ids,
            "security_id": ids + 100,
            "accession": ids + 200,
            "sic2": ids % 4,
            "stage": "eligible",
            "available_after": day - pd.Timedelta(days=1),
            "reported_on": day - pd.Timedelta(days=2),
            "features_known_at": day,
            "lag_ret": rng.normal(size=n),
            "vol": rng.uniform(size=n),
            "size": rng.normal(size=n),
            "impact": rng.uniform(size=n),
            "loss": rng.uniform(0, 0.05, n),
            "loss_known_at": dates[1:].repeat(40),
            "r1": rng.normal(size=n),
        }
    )
    return table, dates


def test_decision_context_is_invariant_to_unresolved_outcomes(sample):
    frame, dates = sample
    origins = frame[frame.day.eq("2015-04-30")].iloc[:3]
    result = h5_context(frame, origins, dates)
    assert result.h5_status.eq("risk_only").all()
    assert result.h5_training_n.eq(11 * 40).all()
    assert result.h5_train_through.eq("2014-12-31").all()
    assert not result.h5_calibrated.any()
    assert "loss" not in result
    assert result[["h5_base", "h5_plus"]].apply(lambda p: p.between(0, 1)).all().all()
    frame.loc[frame.loss_known_at.ge("2015-01-01"), ["loss", "r1"]] = np.nan
    frame.loc[frame.day.gt("2015-04-30"), "impact"] = -10
    pd.testing.assert_frame_equal(result, h5_context(frame, origins, dates))


def test_unknown_clock_is_never_replaced_by_a_proxy_if_supplied(sample):
    frame, dates = sample
    origins = frame[frame.day.eq("2015-01-31")].iloc[:2]
    frame.loc[0, "loss_known_at"] = pd.NaT
    frame.loc[1, "loss_known_at"] = "2015-01-01"
    frame.loc[2, "loss_known_at"] = frame.loc[2, "day"]
    frame.loc[3, "features_known_at"] = pd.NaT
    frame.loc[4, "available_after"] = frame.loc[4, "day"]
    frame.loc[5, "reported_on"] = frame.loc[5, "day"]
    frame.loc[origins.index[0], "features_known_at"] = "2015-02-01"
    res = h5_context(frame, origins, dates)
    assert res.h5_training_n.eq(11 * 40 - 6).all()
    assert res.h5_status.tolist() == ["origin_unavailable", "risk_only"]
    assert pd.isna(res.h5_plus.iloc[0])


def test_archive_clock_is_flagged_and_mismatched_filing_is_unavailable(sample):
    frame, dates = sample
    origins = frame[frame.day.eq("2015-04-30")].iloc[:2].copy()
    origins.iloc[0, origins.columns.get_loc("accession")] = -1
    archive = frame.drop(columns=["features_known_at", "loss_known_at"])
    result = h5_context(archive, origins, dates)
    assert result.h5_clock.eq("retrospective_market_session_proxy").all()
    assert result.h5_status.tolist() == ["origin_unavailable", "risk_only"]
    with pytest.raises(ValueError, match="unique"):
        h5_context(archive, pd.concat([origins, origins]), dates)
    with pytest.raises(ValueError, match="pre-holdout"):
        h5_context(archive, origins.assign(day="2022-01-31"), dates)


def test_no_probability_on_single_class_or_short_history(sample):
    frame, dates = sample
    frame["loss"] = 0.005
    origins = frame.iloc[[0, 480]]
    result = h5_context(frame, origins, dates)
    assert result.h5_status.tolist() == ["insufficient_history", "unidentified_fit"]
    assert result[["h5_base", "h5_plus"]].isna().all().all()


def test_conditional_models_share_annual_clock_and_missing_holm_slots(sample):
    frame, _ = sample
    res = evaluate(frame, model="both", holdout_year=2016)
    assert res["decision"] == "NO_ACTION"
    assert res["last_permitted_date"] == "2015-12-31"
    h5 = res["results"]["H5"]
    assert h5["role"] == "risk_only"
    assert h5["forecast"]["years"]["2015"]["training"] == 440
    assert h5["forecast"]["scored"] == 440
    assert h5["event_diagnostic"]["scored"] == 440
    assert not h5["event_diagnostic"]["calibrated"]
    assert h5["holm"] == pytest.approx(min(6 * h5["p"], 1))
    assert res["results"]["H4"]["status"] == "blocked"
    assert res["results"]["H6"]["holm"] == 1
    json.dumps(res, allow_nan=False)


def test_h4_requires_same_filing_and_valid_as_of_fcff(sample):
    frame, _ = sample
    frame = frame.assign(
        excess12=frame.r1,
        excess12_known_at=frame.day + pd.offsets.MonthEnd(12),
        book_to_market=2,
    )
    assert "fcff_per_share" in contracts()["H4"]["required"]
    assert evaluate(frame)["results"]["H4"]["status"] == "blocked"
    estimates = frame[KEY].assign(
        fcff_per_share=frame.impact * 100,
        price=50,
        available_from=frame.day,
        status="both",
    )
    estimates.loc[0, "status"] = "fcfe_only"
    estimates.loc[1, "price"] = 0
    estimates.loc[2, "available_from"] = "2016-01-01"
    estimates = pd.concat([estimates, estimates.iloc[[3]]])
    h4 = evaluate(attach_valuations(frame, estimates))["results"]["H4"]
    assert h4["signal"] == "fcff_gap"
    assert h4["coverage"]["unusable_valuations"] == 4


def test_h6_rejects_mismatched_risk():
    dates = pd.date_range("2015-01-31", "2015-12-31", freq="ME")
    ledger = pd.DataFrame(
        {
            "date": dates.repeat(4),
            "history_end": (dates - pd.offsets.MonthEnd(1)).repeat(4),
            "label_known_at": dates.repeat(4),
            "ex_ante_vol": 0.01,
            "gross": 0.75,
            "turnover": 0.1,
            "fee": 0.0001,
            "RF": 0.0,
            "net": 0.001,
            "name": ["vol_inverse", "vol_equal", "gross_inverse", "gross_equal"] * 12,
        }
    )
    assert evaluate(matched=ledger, holdout_year=2016)["results"]["H6"]["mean"] == 0
    ledger.loc[0, "ex_ante_vol"] += 0.01
    h6 = evaluate(matched=ledger, holdout_year=2016)["results"]["H6"]
    assert h6["status"] == "blocked"
    assert h6["holm"] == 1.0
