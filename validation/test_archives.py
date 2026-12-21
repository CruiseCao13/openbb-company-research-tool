"""Run alongside archives.py with pytest in a private workspace."""

from io import BytesIO
from zipfile import ZipFile
import pytest
from research.panel.archives import names, parse, build


def test_archive_filters():
    with ZipFile(BytesIO(), "w") as z:
        for name in [
            "Stocks/ibr.us.txt",
            "Data/Stocks/ibr.us.txt",
            "ETFs/ibr.us.txt",
            "stocks/C.csv",
            "stocks/TEST-A.csv",
        ]:
            z.writestr(name, "")
        assert list(names(z, "marjanovic")) == [("Stocks/ibr.us.txt", "IBR")]
        assert list(names(z, "yahoo")) == [
            ("stocks/C.csv", "C"),
            ("stocks/TEST-A.csv", "TEST-A"),
        ]


def test_no_made_up_adjusted_closes():
    source = b"date,open,high,low,close,volume,Name\n2010-01-04,10,10,9,9,0,SYN\n2022-03-01,2,3,1,2,3,SYN\n"
    table = parse(source, None)
    assert len(table) == 1
    assert table["adj_close"].to_pylist() == [None]
    assert table["ticker"].to_pylist() == ["SYN"]
    assert table["volume"].to_pylist() == [0.0]


def test_adjusted_two_columns():
    data = b"Date,Open,High,Low,Close,Adj Close,Volume\n2010-01-04,8,10,7,9,8.25,2\n"
    row = parse(data, "SYN").to_pylist()[0]
    assert row["adj_close"] == 8.25 and row["close"] == 9


def test_tampered_source(tmp_path):
    (tmp_path / "kag-stock.zip").write_bytes(b"bad")
    with pytest.raises(ValueError, match="archive mismatch"):
        build(tmp_path, tmp_path, "marjanovic")
