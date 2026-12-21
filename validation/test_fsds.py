"""Small synthetic SEC fixtures. Do not fetch or read any production data."""

import io
import zipfile
import pytest
import pandas as pd
from research.panel.fsds import SUB, asof, extract, parse, process


CFO_TAG = "NetCashProvidedByUsedInOperatingActivities"


def fixture():
    out = io.BytesIO()
    sub = ["\t".join(SUB)]
    for adsh, form, accepted in [
        ("a", "10-K", "2017-02-28 22:00:00.0"),
        ("b", "10-K/A", "2017-04-01 18:00:00.0"),
        ("c", "10-K", "2016-12-12 19:00:00.0"),
    ]:
        row = dict(
            adsh=adsh,
            cik="7",
            sic="2001",
            form=form,
            accepted=accepted,
            filed=accepted[:10].replace("-", ""),
            period="20161231",
        )
        sub.append("\t".join(row.get(k, "") for k in SUB))
    lines = [
        "adsh tag version ddate qtrs uom segments coreg value footnote".replace(
            " ", "\t"
        )
    ]

    def add(tag, x, span=4, unit="USD", accession="a", segment="", coreg=""):
        lines.append(
            "\t".join(
                [
                    accession,
                    tag,
                    "us-gaap/2016",
                    "20161231",
                    str(span),
                    unit,
                    segment,
                    coreg,
                    str(x),
                    "",
                ]
            )
        )

    add(CFO_TAG, 40)
    add(CFO_TAG, 200, 1)
    add(CFO_TAG, 200, unit="EUR")
    add(CFO_TAG, 200, segment="partial")
    add(CFO_TAG, 200, coreg="other")
    add("PaymentsToAcquirePropertyPlantAndEquipment", 7)
    add("CommonStockSharesOutstanding", 101, 0, "shares")
    add("CommonStockSharesOutstanding", 95, 0, "USD")
    add("Assets", 100, 0)
    add("Assets", 101, 0)
    add(CFO_TAG, 50, accession="b")
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("sub.txt", "\n".join(sub) + "\n")
        z.writestr("num.txt", "\n".join(lines) + "\n")
    with zipfile.ZipFile(out) as z:
        return parse(z)


def test_cash_flow_span_currency_share_basis_and_duplicate_rejection():
    original = fixture().iloc[0]
    assert original.cik == "0000000007" and original.sic2 == "20"
    assert original.fcf_proxy == 33 and original.shares == 101
    assert original.ambiguous and pd.isna(original.assets)


def test_asof_without_future_amendment_or_implicit_fill():
    df = fixture()
    assert asof(df, "2017-02-28").empty
    assert asof(df, "2017-04-01").cfo.item() == 40
    latest = asof(df, "2017-04-02")
    assert latest.cfo.item() == 50 and pd.isna(latest.fcf_proxy.item())


def test_digest_and_quarantine_before_parsing(tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="digest"):
        extract(bad, dict(sha256="0", quarter="2010q2"))
    with pytest.raises(ValueError, match="holdout"):
        process(tmp_path, "2022q1")
