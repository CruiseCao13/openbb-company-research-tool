"""Offline synthetic EDGA Rule 605 regression checks."""

from io import BytesIO
import json
from zipfile import ZipFile

import pandas as pd
import pytest
from research.panel.executions import BASE, eligible, read_month, read_rows

CELL = "J|EDGJ|202106|X|12|21|4|800|300|300|200|450|50|0|0|0|0.001|0.030|10|0.01|0|480|0|10|0.01|0"


def archive(*rows):
    b = BytesIO()
    with ZipFile(b, "w") as z:
        z.writestr("jedgj202106.dat", "\r\n".join(rows) + "\r\n")
    return b.getvalue()


def test_venue_fields():
    df, a = read_rows(
        archive(CELL, CELL.replace("|21|", "|22|"), CELL.replace("|X|", "|AAPL|")),
        "202106",
    )
    assert a["source_rows"] == 3 and a["accepted"] == 1
    assert df.executed.item() == 500 and df.effective.item() * 50 == pytest.approx(1.5)


@pytest.mark.parametrize(
    "line",
    [
        CELL.replace("450|50", "450|40"),
        CELL.replace("|480|", "|490|"),
        CELL.replace("|0.030|", "||"),
    ],
)
def test_mismatch_excluded(line):
    d, a = read_rows(archive(line), "202106")
    assert d.empty and a["excluded_inconsistent"] == 1


def test_bad_header_duplicate_or_venue():
    for data in [
        archive(CELL, CELL),
        archive(CELL.replace("202106", "202105")),
        archive(CELL.replace("EDGJ", "TEST")),
        archive("1|2|3"),
    ]:
        with pytest.raises(ValueError):
            read_rows(data, "202106")


def test_modified_digest(tmp_path):
    (tmp_path / "edga202106").write_bytes(archive(CELL))
    log = {"url": BASE + "202106.zip", "status": 200, "sha256": "0" * 64}
    (tmp_path / "edga202106.json").write_text(json.dumps(log))
    with pytest.raises(ValueError, match="untrusted"):
        read_month(tmp_path, "202106")


def test_next_month_whole_spell():
    d = pd.DataFrame(
        dict(
            security_id=["a", "b", "c"],
            ticker=["X", "Y", "Z"],
            day=pd.Timestamp("2020-02-28"),
            start_date=pd.Timestamp("2017-01-01"),
            end_date=pd.to_datetime(["2020-03-31", "2020-03-27", None]),
            cik="9",
            sic2="11",
            collision=False,
            impact=0.1,
            close=100.0,
            vol=0.02,
            size=10.0,
            flag=False,
        )
    )
    q = eligible(d)
    assert list(q.ticker) == ["X", "Z"]
    assert q.report.eq(202003).all()
    with pytest.raises(ValueError, match="ambiguous"):
        eligible(pd.concat([d, d]))
