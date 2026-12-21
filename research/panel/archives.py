"""Capture-pinned bulk daily quote loader. Run with RAW_DIR OUTPUT_DIR. Private research only."""

import datetime as dt
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as csv
import pyarrow.parquet as pq

COLUMNS = ["open", "high", "low", "close", "volume", "adj_close"]
SCHEMA = pa.schema(
    [("date", pa.date32()), ("ticker", pa.string())]
    + [(c, pa.float64()) for c in COLUMNS]
)
SOURCES = {
    "iex": (
        "kag-sp500.zip",
        "4f775195e67179c9c19b63f084e5f2e049fae734023f9d10e233388d6423752a",
    ),
    "marjanovic": (
        "kag-stock.zip",
        "d9317c8fb2d63b9b00db5f933b6c9639d2bf7ea3b918169bb5cec5903dce85a1",
    ),
    "yahoo": (
        "kag-jackson.zip",
        "072d36a18e3e2f675e7775fcd4ff1af6508a439dc7c39d73ce3be2b432f0f356",
    ),
}


def names(archive, source):
    if source == "iex":
        yield "all_stocks_5yr.csv", None
    for n in archive.namelist():
        if source == "marjanovic" and n.startswith("Stocks/") and n.endswith(".us.txt"):
            yield n, n[7:-7].upper()
        if source == "yahoo" and n.startswith("stocks/") and n.endswith(".csv"):
            yield n, n[7:-4].upper()


def parse(raw, ticker):
    data = csv.read_csv(
        pa.BufferReader(raw),
        read_options=csv.ReadOptions(use_threads=False),
        convert_options=csv.ConvertOptions(
            column_types={
                "Date": pa.date32(),
                "date": pa.date32(),
                "Name": pa.string(),
            },
            strings_can_be_null=False,
        ),
    )
    data = data.rename_columns([k.lower().replace(" ", "_") for k in data.column_names])
    data = data.filter(
        pc.and_(
            pc.greater_equal(data["date"], dt.date(2010, 1, 1)),
            pc.less_equal(data["date"], dt.date(2021, 12, 31)),
        )
    )
    symbols = data["name"] if ticker is None else pa.repeat(ticker, len(data))
    arrays = [data["date"], symbols]
    for c in COLUMNS:
        value = (
            pa.nulls(len(data), type=pa.float64())
            if c == "adj_close" and c not in data.column_names
            else data[c].cast(pa.float64())
        )
        arrays.append(value)
    return pa.Table.from_arrays(arrays, schema=SCHEMA)


def build(path, out, source):
    basename, digest = SOURCES[source]
    original = path / basename
    with original.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError("archive mismatch")
    result = {
        "file": basename,
        "sha256": digest,
        "source": source,
        "empty": [],
        "no_rows_in_window": 0,
        "rows": 0,
        "file_count": 0,
    }
    temp = out / (source + ".tmp")
    with (
        zipfile.ZipFile(original) as archive,
        pq.ParquetWriter(temp, SCHEMA, compression="zstd") as writer,
    ):
        chunks = []
        n = 0
        for key, ticker in names(archive, source):
            b = archive.read(key)
            result["file_count"] += 1
            if not b.strip():
                result["empty"].append(key)
                continue
            table = parse(b, ticker)
            if not len(table):
                result["no_rows_in_window"] += 1
                continue
            chunks.append(table)
            n += len(table)
            result["rows"] += len(table)
            if n >= 80000:
                writer.write_table(pa.concat_tables(chunks))
                chunks = []
                n = 0
        if chunks:
            writer.write_table(pa.concat_tables(chunks))
    temp.replace(out / (source + ".parquet"))
    (out / (source + ".json")).write_text(json.dumps(result, indent=2) + "\n")
    print(
        source, result["rows"], result["file_count"], len(result["empty"]), flush=True
    )


if __name__ == "__main__":
    path, out = map(Path, sys.argv[1:3])
    out.mkdir(exist_ok=True)
    for source in sys.argv[3:] or SOURCES:
        build(path, out, source)
