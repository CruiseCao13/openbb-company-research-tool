"""Offline French adapter boundary and provenance regressions."""

import json
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import pandas as pd
import pytest

from research.panel.french import BASE, FILES, first_returns, replay


def test_first_table_only_window_and_units():
    data = b"desc\n,Mom\n200912,99\n201001,2\n201002,-99.99\n201003,-999\n202201,not-parsed\n\n,Mom\n201001,-88\n"
    f = first_returns(data, "momentum")
    assert f.index.equals(pd.date_range("2010-01-31", periods=3, freq="ME"))
    assert f.iloc[0, 0] == pytest.approx(0.02)
    assert f.Mom.isna().sum() == 2


def test_daily_controls():
    frame = first_returns(
        b"desc\n,Mom\n20100104,-2.5\n20220103,999\n", "momentum_daily"
    )
    assert frame.index.tolist() == [pd.Timestamp("2010-01-04")]
    assert frame.Mom.iloc[0] == pytest.approx(-0.025)


@pytest.mark.parametrize(
    "data",
    [
        b"desc\n,Mom\n201001,2\n201001,1\n",
        b"desc\n,Mom\n201001,1,0\n",
        b"desc\n,Mom\n201001,inf\n",
        b"desc\n,extra\n201001,2\n",
    ],
)
def test_reject_invalid_table(data):
    with pytest.raises(ValueError):
        first_returns(data, "momentum")


def test_equal_weight_not_accepted():
    bad = b"Average Equal Weighted Returns -- Monthly\n,Lo 30,Hi 30,Lo 20,Hi 20\n201001,1,2,3,4\n"
    with pytest.raises(ValueError, match="weighting"):
        first_returns(bad, "profitability")


def test_tampered_file(tmp_path):
    body = b"desc\n,Mom\n201001,1\n"
    archive = BytesIO()
    with ZipFile(archive, "w") as z:
        z.writestr("test.csv", body)
    path = tmp_path / "momentum.zip"
    path.write_bytes(archive.getvalue())
    log = dict(
        url=BASE + FILES["momentum"] + "_CSV.zip",
        status=200,
        sha256=sha256(path.read_bytes()).hexdigest(),
        member="test.csv",
        csv_sha256=sha256(body).hexdigest(),
    )
    (tmp_path / "momentum.json").write_text(json.dumps(log))
    assert replay(tmp_path, "momentum").iloc[0, 0] == 0.01
    path.write_bytes(path.read_bytes() + b"x")
    with pytest.raises(ValueError, match="source mismatch"):
        replay(tmp_path, "momentum")
