"""Extract one frozen issuer disclosure pair; not a generic SEC replacement.

Uses existing pandas/lxml environment. Raw files and normalized facts stay private.
"""
import hashlib
import json
from pathlib import Path
import sys
import pandas as pd

PINS = {
    "issuer-2020.html": "803651b22d640af3c1f9e258a04f4cc30fbee7d7a4343aa0fe4f8c9b1c2e8990",
    "issuer-2022.html": "76f299a53f1aaae6410467b4017b6c7a25bb4bc743e2b7ea18d3b35e283d1a8b",
}


def amount(table, row, col, label):
    if str(table.iloc[row, 0]) != label:
        raise ValueError("disclosure table layout changed")
    value = str(table.iloc[row, col]).strip().replace("$", "").replace(",", "")
    return float(value.replace("(", "-").replace(")", "")) * 1_000_000


def extract(root):
    tables = {}
    for name, pin in PINS.items():
        body = (root / name).read_bytes()
        if hashlib.sha256(body).hexdigest() != pin:
            raise ValueError("source hash mismatch")
        tables[name] = pd.read_html(root / name, encoding="utf-8")
    prior = tables["issuer-2020.html"]
    # Header checks prevent accidentally reading the quarterly columns as FY.
    if str(prior[10].iloc[3, 10]) != "2020" or str(prior[10].iloc[3, 14]) != "2019":
        raise ValueError("annual income year columns changed")
    if str(prior[12].iloc[3, 2]) != "2020" or str(prior[12].iloc[3, 6]) != "2019":
        raise ValueError("annual cash-flow year columns changed")
    rows = []
    for year, income_col, cash_col in [(2019, 14, 6), (2020, 10, 2)]:
        row = dict(cik="0000106640", fiscal_year=year, disclosed_on="2021-01-27",
                   source_file="issuer-2020.html", source_sha256=PINS["issuer-2020.html"],
                   disclosure_type="issuer_earnings_release_not_certified_10K")
        row.update(revenue=amount(prior[10], 5, income_col, "Net sales"),
                   operating_income=amount(prior[10], 14, income_col, "Operating profit"),
                   cfo=amount(prior[12], 21, cash_col, "Cash provided by (used in) operating activities"),
                   capex=-amount(prior[12], 23, cash_col, "Capital expenditures"))
        rows.append(row)
    later = tables["issuer-2022.html"]
    # Separate target table; never append target to the forecast history.
    if str(later[12].iloc[3, 1]) != "2022":
        raise ValueError("outcome year column changed")
    outcome = dict(cik="0000106640", fiscal_year=2022, disclosed_on="2023-01-30",
                   source_file="issuer-2022.html", source_sha256=PINS["issuer-2022.html"],
                   cfo=amount(later[12], 21, 1, "Cash provided by (used in) operating activities"),
                   capex=-amount(later[12], 23, 1, "Capital expenditures"))
    result = dict(prior=rows, outcome=outcome, source_sha256=PINS)
    destination = root / "normalized.json"
    with destination.open("x") as output:
        json.dump(result, output, indent=2, allow_nan=False)
    return result


if __name__ == "__main__":
    extract(Path(sys.argv[1]).resolve())
