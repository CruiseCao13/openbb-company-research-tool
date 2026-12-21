"""Artificial coverage, event and identity fixtures only."""
from pathlib import Path
import sys

import pandas as pd
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts/research_runtime"))
from broader import new_rows
from primary import classify, first_session, validate_detail


def test_after_both_dates_even_if_acceptance_on_weekend():
    idx = pd.to_datetime(["2018-04-06","2018-04-09","2018-04-10"])
    assert first_session(idx,"2018-04-06","2018-04-07 12:30:00")==idx[1]
    assert first_session(idx,"2018-04-09","2018-04-06 13:00:00")==idx[2]


def test_mismatched_document_is_rejected():
    with pytest.raises(ValueError,match="identity"):
        validate_detail(dict(cik="0000000001",accession="0000000001-17-000012",
                             url="https://www.sec.gov/Archives/edgar/data/2/"))


def test_no_common_delisting_by_issuer_alone():
    notice = dict(cik="test",instrument="preferred_purchase_rights",filed="2015-09-01",
                  extinguished="2015-08-17",planned_removal="2015-09-08")
    assert classify(notice,dict(cik="test",share_class="COM"))=="other_instrument"
    for candidate in [dict(cik="other",share_class="COM"),dict(cik="test",share_class="CL B")]:
        assert classify(notice,candidate)=="unresolved"


def test_amendments_and_previous_candidates():
    keys = dict(manager="m",ticker="T",cik="i",cusip="id",share_class="COM")
    marks = pd.DataFrame(dict(**keys,quarter_end=pd.to_datetime(["2017-03-31","2017-06-30","2017-09-30"]),
        reported=pd.to_datetime(["2017-04-18","2017-07-19","2017-10-18"]),
        original_expires=pd.to_datetime(["2017-12-01",None,None])))
    formed = pd.DataFrame(dict(**keys,day=pd.to_datetime(["2017-11-01","2017-11-30","2017-12-01"])))
    good, prior, expired = new_rows(formed,formed.iloc[:1],marks)
    assert (prior,expired)==(1,1)
    assert list(good.day)==[pd.Timestamp("2017-11-30")]


def test_third_quote_excludes_actions_and_does_not_fill_gaps():
    from panel import connect
    from quotes_audit import compare
    days = pd.bdate_range("2016-07-11",periods=5)
    primary = pd.DataFrame(dict(day=days,ticker="T",close=100.,reference_close=[100.,101.,99.,100.,101.],
                           dividend=[0.,0.,1.,0.,0.],factor=False,diff_bp=[None,100.,198.,101.,100.]))
    with connect() as db:
        db.register("bars",primary)
        db.register("calendar",pd.DataFrame(dict(day=days,s=range(5))))
        db.register("third",pd.DataFrame(dict(date=days[:3],ticker="T",close=50.)))
        table = compare(db,5)
    assert table.alignment.tolist()==["primary_only","corporate_action","missing","missing"]
