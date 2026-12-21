"""Small artificial fixtures for contracts only. No financial observations."""
import sys
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "scripts/research_runtime"))
from cash import consecutive
from study import split


def test_never_train_on_immature_or_current_labels():
    d = pd.DataFrame([
        ("2015-01-01","2015-02-01",1), ("2016-09-01","2016-10-01",0),
        ("2016-12-01","2017-01-01",0), ("2017-03-31","2017-05-03",1),
        ("2018-01-01","2018-02-01",0)], columns=["day","end","loss"])
    train, test = split(d, 2017)
    assert list(train.index) == [0, 1]
    assert list(test.index) == [3]
    with pytest.raises(ValueError):
        split(d, 2016)


def test_expired_filing_does_not_restore_stale_report():
    f = pd.DataFrame({"accession": ["a", "b", "c"],
                      "available_from": pd.to_datetime(["2015-03-01", "2016-03-01", "2017-03-01"]),
                      "censor_from": pd.to_datetime([None, "2016-06-01", None]),
                      "fiscal_start": pd.to_datetime(["2014-01-01", "2015-01-01", "2016-01-01"]),
                      "fiscal_end": pd.to_datetime(["2014-12-31", "2015-12-31", "2016-12-31"])})
    assert list(consecutive(f, pd.Timestamp("2016-05-31")).accession) == ["a", "b"]
    assert consecutive(f, pd.Timestamp("2016-06-01")).empty
    assert list(consecutive(f, pd.Timestamp("2017-03-01")).accession) == ["c"]


def test_conflicts_and_missing_bars_are_quarantined():
    pytest.importorskip("research.decision.historical")
    from origins import quotes
    from research.panel.reconciliation import LIMITS
    idx = pd.date_range("2017-01-03", periods=3)
    f = pd.DataFrame(dict(open=5., close=6., dividend=0., volume=1000., factor=False, diff_bp=0.),
                     index=idx)
    assert quotes(f.iloc[:2], idx)[1] == "missing_quote_or_action"
    f.loc[idx[1], "factor"] = True
    assert quotes(f, idx)[1] == "share_basis_change"
    f.loc[idx[1], "factor"] = False
    f.loc[idx[2], "diff_bp"] = LIMITS["price_bp"]+.001
    assert quotes(f, idx)[1] == "material_return_conflict"


def test_damaged_manifest_rejected(tmp_path, monkeypatch):
    pytest.importorskip("research.decision.historical")
    import score
    import json
    lock = tmp_path/"lock.json"
    lock.write_text(json.dumps({"source_sha256": score.digest(score.FILES),
                                "years":{"2015":{"sha256":"broken","origins":1}}}))
    monkeypatch.setattr(score, "LOCK", lock)
    (tmp_path/"lock2015").mkdir()
    (tmp_path/"lock2015/result.json").write_text("{}")
    with pytest.raises(ValueError, match="manifest"):
        score.read_seals(tmp_path)


def test_dispute_reversal_stays_in_audit(tmp_path, monkeypatch):
    pytest.importorskip("research.decision.historical")
    import audit
    import json
    for y in range(2015,2020):
        directory = tmp_path / f"lock{y}"
        directory.mkdir()
        (directory/"exclusions.json").write_text("[]")
    for name in ("market", "score", "audit"):
        (tmp_path/name).mkdir()
    dates = pd.bdate_range("2017-01-03", periods=21)
    monkeypatch.setattr(audit, "session_index", lambda:dates)
    monkeypatch.setattr(audit, "read_seals", lambda _: [{
        "case":{"cik":"issuer", "observed_on":"2016-12-30", "as_of":"2017-01-03"},
        "record":{"evidence":{"reference_return_days":2}}, "ticker":"example"}])
    folder = tmp_path/"score"
    (folder/"missing.json").write_text(json.dumps([
        dict(cik="issuer",day="2016-12-30",end="2017-01-05")]))
    pd.DataFrame(dict(day=dates[:3], ticker="example",close=[10.,10.,10.],
                      reference_close=[10.,11.,10.],diff_bp=[None,1000.,909.09],
                      dividend=0.,factor=False)).to_parquet(tmp_path/"market/bars.parquet")
    pd.DataFrame(dict(cik="sample",origin="2016-12-30",day=dates,stock=0.,cash=0.,
                      market=0.)).to_parquet(folder/"paths.parquet")
    pd.DataFrame([dict(cik="sample",day="2016-12-30",action="sell",net=0.,cost=0.,
                       market_weight=0.,stock_weight=0.)]).to_parquet(folder/"actions.parquet")
    result = audit.audit(tmp_path,tmp_path/"audit")
    assert result["disputes"]["disputed"] == 2
    assert result["sessions"][0]["reconverged"] == 1
    assert len(result["quarantined_sessions"]) == 2


def test_selection_uses_equal_common_dates():
    pytest.importorskip("research.decision.historical")
    from selection import contrast
    # Unequal group sizes and an unmatched date must not change the date weights.
    data = pd.DataFrame([(1,"selected",0.1)]*6 + [(1,"control",0.), (2,"selected",0.),
        (2,"control",0.1), (3,"selected",0.03), (3,"control",0.), (4,"selected",0.5)],
        columns=["day","arm","stock"])
    result = contrast(data)
    assert result["common_dates"] == 3
    assert result["selected_minus_control"] == pytest.approx(.01)
    assert result["omit_date_range"] == pytest.approx([(-.10+.03)/2,(.10+.03)/2])
