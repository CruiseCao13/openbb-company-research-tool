"""All manager fixtures are synthetic. Never use these rows for real inference."""

import pandas as pd
import pytest
from research.panel.manager import differences, link, parse_table, Archive


def test_offline_never_networks(tmp_path):
    with pytest.raises(FileNotFoundError):
        Archive(tmp_path, offline=True).get("missing", "not-a-url")


def test_verify_sec_clock_and_value_units():
    payload = """<informationTable><infoTable><nameOfIssuer>Fixture</nameOfIssuer>
        <titleOfClass>COM</titleOfClass><cusip>123456789</cusip><value>100</value>
        <shrsOrPrnAmt><sshPrnamt>1000</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt>
        </infoTable></informationTable>"""
    row = dict(
        quarter_end="2015-03-31",
        form="13F-HR",
        accepted="2015-05-01T14:00:00Z",
        accession="test",
    )
    header = "0000102909 2015-03-31 2015-05-01 10:00:00"
    assert parse_table(payload, row, header).value_usd.item() == 100000
    with pytest.raises(ValueError):
        parse_table(payload, dict(row, accepted="2015-05-01T18:00:00Z"), header)
    with pytest.raises(ValueError):
        parse_table(payload, dict(row, form="13F-HR/A"), header)


def test_only_adjacent_quarters():
    f = pd.DataFrame(
        dict(
            quarter_end=pd.to_datetime(
                ["2016-03-31", "2016-06-30", "2016-12-31", "2017-03-31"]
            ),
            accepted=pd.to_datetime(
                ["2016-05-04", "2016-08-04", "2017-02-01", "2017-04-18"], utc=True
            ),
            shares=[100, 110, 121, 122],
            cusip=["A", "A", "A", "B"],
            security_id="s",
            cik="3",
            original_expires=pd.Timestamp("2018-01-01", tz="UTC"),
            share_class="COM",
        )
    )
    out = differences(f)
    assert out.share_delta_pct.count() == 1
    assert out.share_delta_pct.dropna().item() == pytest.approx(0.1)
    f.loc[0, "original_expires"] = pd.Timestamp("2016-06-01", tz="UTC")
    assert differences(f).share_delta_pct.isna().all()


def test_unique_name_price_and_prior_publication(tmp_path):
    day = pd.Timestamp("2016-03-31")
    h = pd.DataFrame(
        [
            dict(
                issuer="Fixture Corp",
                original_expires=pd.Timestamp("2018-01-01", tz="UTC"),
                quarter_end=day,
                accepted=pd.Timestamp("2016-05-10", tz="UTC"),
                shares=1000,
                value_usd=100000,
                cusip="123456789",
                share_class="COM",
            )
        ]
    )
    ids = pd.DataFrame(
        [
            dict(
                ticker="TEST",
                name="Fixture Corporation",
                collision=False,
                period="2015-12-31",
                available_after="2016-03-24",
                start_date="2016-01-01",
                end_date=None,
                cik=3,
                security_id="s",
            )
        ]
    )
    prices = tmp_path / "quote.parquet"
    pd.DataFrame([dict(ticker="TEST", date=day, close=100.0)]).to_parquet(
        prices, index=False
    )
    assert len(link(h, ids, prices)) == 1
    assert link(h, ids.assign(available_after="2016-04-01"), prices).empty
    assert link(h.assign(value_usd=105000), ids, prices).empty
    assert link(h, ids.assign(period="2012-12-31"), prices).empty
    conflict = pd.concat(
        [ids, ids.assign(available_after="2016-03-30", collision=True)]
    )
    assert link(h, conflict, prices).empty
    multiple = pd.concat([ids, ids.assign(security_id="s2", ticker="TEST2")])
    assert link(h, multiple, prices).empty
