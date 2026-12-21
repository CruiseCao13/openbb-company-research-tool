"""Small synthetic SGML/XBRL fixtures, no network."""

from datetime import date, datetime

import pytest

from research.panel.filing_clock import (
    consolidated,
    documents,
    first_session,
    pieces,
    read_header,
    window,
)

HEADER = b"""<SEC-HEADER>
<ACCEPTANCE-DATETIME>20190301213049
ACCESSION NUMBER: 0000000001-19-000009
CONFORMED SUBMISSION TYPE: 10-K
CONFORMED PERIOD OF REPORT: 20181229
FILED AS OF DATE: 20190304
CENTRAL INDEX KEY: 0000000001
</SEC-HEADER>"""

XML = b"""<xbrl xmlns="http://www.xbrl.org/2003/instance"
 xmlns:g="http://fasb.org/us-gaap/2018" xmlns:iso4217="http://www.xbrl.org/2003/iso4217">
<unit id="money"><measure>iso4217:USD</measure></unit>
<context id="ct"><entity><identifier>1</identifier></entity><period>
<instant>2018-12-29</instant></period></context>
<context id="yr"><entity><identifier>1</identifier></entity><period>
<startDate>2017-12-31</startDate><endDate>2018-12-29</endDate></period></context>
<g:Assets contextRef="ct" unitRef="money">125</g:Assets>
<g:NetIncomeLoss contextRef="yr" unitRef="money">-80</g:NetIncomeLoss>
</xbrl>"""


def test_extraction_preserves_primary_only_and_instance():
    doc = (
        HEADER
        + b"""
<DOCUMENT>
<TYPE>10-K
<FILENAME>firm.htm
<TEXT>annual</TEXT>
</DOCUMENT>
<DOCUMENT>
<TYPE>EX-31
<FILENAME>discard.htm
<TEXT>certification</TEXT>
</DOCUMENT>
<DOCUMENT>
<TYPE>EX-101.INS
<FILENAME>financial.xml
<TEXT><XBRL>"""
        + XML
        + b"</XBRL></TEXT></DOCUMENT>"
    )
    capture = pieces(doc, "10-K", "financial.xml")
    assert b"certification" not in capture
    name, _, xml = documents(capture, "10-K", "financial.xml")
    assert name == "firm.htm" and xml == XML
    with pytest.raises(ValueError):
        pieces(doc, "10-K", "missing.xml")


def test_wall_clock_and_defer_through_later_filing():
    h = read_header(HEADER)
    assert h["accepted"] == datetime(2019, 3, 1, 21, 30, 49)
    sessions = [date(2019, 3, i) for i in (1, 4, 5)]
    assert first_session(sessions, h["filed"], h["accepted"]) == sessions[2]
    assert first_session(sessions[:2], h["filed"], h["accepted"]) is None


@pytest.mark.parametrize(
    "bad",
    [
        HEADER.replace(b"20190301213049", b"20220301213049"),
        HEADER.replace(b"20181229", b"20191229"),
        HEADER.replace(
            b"CENTRAL INDEX KEY:", b"CENTRAL INDEX KEY: 2\nCENTRAL INDEX KEY:"
        ),
    ],
)
def test_reject_ambiguous_future_or_sealed(bad):
    with pytest.raises(ValueError):
        read_header(bad)


def test_revision_censors_original_and_never_backfills():
    h = read_header(HEADER)
    h["first_session"] = date(2019, 3, 5)
    amendment = {
        **h,
        "form": "10-K/A",
        "accepted": datetime(2019, 3, 8, 15),
        "filed": date(2019, 3, 8),
        "first_session": date(2019, 3, 11),
    }
    assert window(h, amendment) == (date(2019, 3, 5), date(2019, 3, 11))
    for invalid in (
        {"cik": "2"},
        {"first_session": None},
        {"period": date(2018, 12, 30)},
        {"first_session": date(2019, 3, 5)},
    ):
        with pytest.raises(ValueError):
            window(h, {**amendment, **invalid})


def test_consolidated_context_and_annual_flow():
    period = date(2018, 12, 29)
    values = consolidated(XML, "0000000001", period)
    assert values == {"assets": 125, "net_income": -80, "cfo": None, "capex": None}
    for bad in (
        XML.replace(b"</entity>", b"<segment/></entity>"),
        XML.replace(b":USD", b":EUR"),
        XML.replace(b"2018-12-29", b"2018-12-31"),
    ):
        assert all(x is None for x in consolidated(bad, "0000000001", period).values())


def test_conflicting_fact_is_unusable():
    conflict = XML.replace(
        b"</xbrl>", b'<g:Assets contextRef="ct" unitRef="money">127</g:Assets></xbrl>'
    )
    assert consolidated(conflict, "0000000001", date(2018, 12, 29))["assets"] is None


def test_changed_manifest_rejected():
    from research.panel.filing_clock import checked_manifest

    with pytest.raises(ValueError, match="unrecognized archival"):
        checked_manifest(b"[]")
