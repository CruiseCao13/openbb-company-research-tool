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


def test_offsets_follow_local_calendar_and_do_not_fix_unverified_values():
    from exceptions_check import classify_clock
    assert classify_clock("2018-03-09 13:00",18000)=="offset_compatible"
    assert classify_clock("2018-03-12 13:00",18000)=="other"
    assert classify_clock("2018-03-12 13:00",14400)=="offset_compatible"
    assert classify_clock("2018-03-12 13:00",0)=="exact"
    assert classify_clock(None,None)=="missing"


def test_equal_positions_can_remove_a_majority_but_never_certify():
    from exceptions_check import collapse
    p = pd.DataFrame(dict(q=[1]*5,cik=["a"]*5,cusip=["x"]*5,manager_cik=list("abcde"),
                          shares=[1,2,3,4,4],value_usd=[1,2,4,9,9],match=[True,True,False,False,False]))
    counts = collapse(p).iloc[0]
    assert counts["size"]==4 and not counts.reject and not counts.support
    with pytest.raises(ValueError,match="ambiguous"):
        collapse(pd.concat([p,p]))


def test_review_follows_the_exact_exchange_issue_only():
    from issue_scope import assess, key
    filing = dict(exchange="0000876661",issuer="0000000001",signed="2017-08-07",
        source="https://www.sec.gov/Archives/edgar/data/876661/000087666117000123/primary_doc.xml",
        instrument="Corporate Units")
    docs = {key(filing):filing}
    alert = dict(cik=filing["issuer"],form="25-NSE",share_class="COM",
        filed=filing["signed"],accession="0000876661-17-000123")
    assert assess(alert,docs)=="other_instrument"
    for field,value in [("cik","0000000002"),("form","25"),("filed","2017-08-08"),
                        ("share_class","CL A"),("accession","unknown")]:
        assert assess(dict(alert,**{field:value}),docs)=="unresolved"
    with pytest.raises(ValueError):
        key(dict(filing,source=filing["source"].replace("www.sec.gov","example.org")))


def test_repeat_requires_full_same_ticker_ohlc_and_trading_session_bounds():
    from panel import connect
    from quote_dates import repeats
    with connect() as db:
        calendar = pd.DataFrame(dict(day=pd.bdate_range("2017-01-03",periods=24),s=range(24)))
        feed = pd.DataFrame(dict(date=calendar.day.iloc[[0,1,2,23]].values,
            name=["A"]*4,open=[1]*4,high=[3,3,4,3],low=[1]*4,close=[2]*4,volume=[30,35,20,40]))
        db.register("reference_bars",feed)
        db.register("affected",pd.DataFrame(dict(ticker=["A"])))
        db.register("calendar",calendar)
        result = repeats(db)
    assert result.copies.tolist()==[1,1,0,0]
    assert result.first_offset.tolist()[:2]==[1,-1]


def test_whole_minutes_do_not_override_the_next_trading_session():
    from vintages import timing
    idx = pd.to_datetime(["2019-08-30","2019-09-03","2019-09-04"])
    x = pd.DataFrame(dict(filed=[idx[0]]*3,available_from=[idx[1]]*3,
        accepted=[pd.Timestamp("2019-08-30 17:11:44")]*3,
        comparison=pd.to_datetime(["2019-08-30 17:11","2019-09-03 17:11",None])))
    y = timing(x,idx)
    assert y.result.tolist()==["same_minute","session_disagreement","missing"]
    assert y.accepted.equals(x.accepted)


def test_reported_loss_is_not_a_missing_fact():
    from coverage_gap import tax_reasons
    x = pd.DataFrame(dict(fcff=["missing_tax_or_nonpositive_pretax"]*4,
        pretax=[None,0,-1,1],tax=[None,1,2,None]))
    assert tax_reasons(x).tolist()==["pretax_not_reported","nonpositive_pretax",
                                      "nonpositive_pretax","missing_tax"]
    with pytest.raises(ValueError):
        tax_reasons(x.assign(pretax=1,tax=1))


def test_archive_tsv_is_bounded_and_requires_the_declared_table(tmp_path):
    import json
    import zipfile
    from census import tab
    path = tmp_path/"tables.zip"
    data = "a\tb\n" + "1\t2\n"*180000 + '2\t"quoted"\n'
    with zipfile.ZipFile(path,"w") as z:
        z.writestr("test.json",json.dumps({"num.txt":data,"sub.txt":"b\n"}))
    with zipfile.ZipFile(path) as z:
        tab(z,"test.json",tmp_path/"fields","num")
        assert (tmp_path/"fields").read_text()==data
        with pytest.raises(ValueError):
            tab(z,"test.json",tmp_path/"missing","not_found")


def test_income_bridge_uses_signed_income_of_the_same_issuer():
    from types import SimpleNamespace
    from basis import reconciled
    r = SimpleNamespace(cik="0000000001",accession="0000000001-17-000001",
          document="https://www.sec.gov/Archives/edgar/data/1/000000000117000001/annual.htm",
          implied=50,alternative=60,affiliate_usd=-10)
    assert reconciled(r)
    r.affiliate_usd=10
    assert not reconciled(r)
    r.cik="2"
    with pytest.raises(ValueError):
        reconciled(r)


def test_classification_preserves_session_conflicts():
    from basis import bucket
    x = pd.DataFrame(dict(accepted=pd.to_datetime(["2019-06-13 12:11:30"]*4),
        comparison=pd.to_datetime(["2019-06-13 12:12","2019-06-13 16:11","2019-06-13 16:12",None]),
        result=["other","other","session_disagreement","missing"]))
    assert bucket(x).tolist()==["following_minute","utc_offset","different_session","missing"]


def test_manager_tiers_reuse_only_the_correct_inputs(tmp_path):
    import pool
    import roster
    view = roster.paths(tmp_path,"tier2")
    assert pool.Paths(view,{"managers/positions.parquet":"pool/positions.parquet"})/"managers/positions.parquet"==tmp_path/"tier2/positions.parquet"
    assert view/"pool_group_07"==tmp_path/"tier2_group_07"
    assert view/"pool_candidates"==tmp_path/"tier2_candidates"
    assert view/"market/marks.parquet"==tmp_path/"market/marks.parquet"
    assert roster.earlier("tier2")==["pool","tier1"]
    with pytest.raises(ValueError):
        roster.paths(tmp_path,"tier3")


def test_review_block_must_be_pinned_and_cannot_repeat_an_issuer_day(tmp_path):
    from closeout import release,check_population
    with pytest.raises(ValueError,match="unregistered"):
        release(tmp_path,"unknown")
    for name in ("candidates","additional_candidates","pool_candidates","tier1_candidates","tier2_candidates"):
        (tmp_path/name).mkdir()
        pd.DataFrame(dict(cik=["test"],day=["2017-01-01"])).to_parquet(tmp_path/name/"candidates.parquet")
    with pytest.raises(ValueError,match="overlapping"):
        check_population(tmp_path)


def test_missing_8k_detail_is_not_a_negative_earnings_label():
    from gate_review import label
    assert label(0,0,0)=="no_nearby_filing"
    assert label(0,1,2)=="unknown_item"
    assert label(0,0,1)=="other_8k"
    assert label(1,1,2)=="results_item"


def test_breach_date_requires_complete_reconciled_path():
    from gate_review import limits
    from types import SimpleNamespace
    x = pd.DataFrame(dict(day=pd.bdate_range("2017-01-03",periods=21),stock=[-.06]+[0.]*20,
                          market=[0.]*21,cash=[0.]*21))
    a = SimpleNamespace(end=str(x.day.iloc[-1].date()),stock_weight=.1,market_weight=0.,
                        cost=0.,worst_contribution=.006,miss=True)
    assert limits(a,x)==x.day.iloc[0]
    with pytest.raises(ValueError):
        limits(a,x.iloc[1:])
    a.miss=False
    with pytest.raises(ValueError):
        limits(a,x)


def test_event_sql_keeps_blank_duplicate_and_missing_item_lists_unknown():
    from gate_review import link_events
    from panel import connect
    with connect() as db:
        db.execute("""create table risk as select 1 as pair,'x' as cik,date '2017-03-03' as anchor;
               create table m as select 'x' as cik,'8-K' as form,date '2017-03-03' as filed,
               unnest(['a','b','c','d','e']) as accession;
               create table idx as select *, '2.02' as items,true as results_item from m
               where accession in ('a','d');
               insert into idx select * from idx where accession='d';
               insert into idx select *,' ',false from m where accession='b';
               create table a as select 'x' as cik,'e' as accession,true as item_confirmed""")
        row = link_events(db).iloc[0]
    assert (row.nearby,row.hits,row.missing)==(5,2,3)


def test_item_presence_is_monotone_over_multiple_filings():
    from event_details import verdict
    known = {"x":["9.01"],"y":["2.02"]}
    assert verdict(["x","z"],known)=="unknown_item"
    assert verdict(["y","z"],known)=="results_item"
    assert verdict(["x"],known)=="other_8k"
    with pytest.raises(ValueError):
        verdict([],known)
