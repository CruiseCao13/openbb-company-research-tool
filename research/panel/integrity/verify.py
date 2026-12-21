"""Independent row arithmetic on private inputs, without the model code paths."""

import csv
from io import TextIOWrapper
from zipfile import ZipFile
import math
import pandas as pd
import numpy as np


def check_spreads(raw, path, summary):
    df = pd.read_parquet(path)
    totals = {}
    for month, d in df.groupby("report"):
        rows = {(str(t.ticker), str(t.kind)): t for t in d.itertuples()}
        if len(rows) != len(d):
            raise ValueError("venue duplicates")
        with ZipFile(raw / ("edga" + str(month))) as z:
            for row in csv.reader(
                TextIOWrapper(z.open(z.namelist()[0])),
                delimiter="|",
                quoting=csv.QUOTE_NONE,
            ):
                if not row or row[5] != "21" or (row[3], row[4]) not in rows:
                    continue
                t = rows.pop((row[3], row[4]))
                quantity = int(row[9]) + int(row[10])
                ok = (
                    quantity == int(row[18]) + int(row[21]) + int(row[23]) == t.executed
                )
                if not ok or float(row[17]) != t.effective or row[2] != str(month):
                    raise ValueError("venue mismatch")
                a = totals.setdefault(row[4], [0, 0.0, 0])
                a[0] += quantity
                a[1] += float(row[17]) * quantity
                a[2] += 1
        if rows:
            raise ValueError("missing venue records")
    for k, label in [("11", "market"), ("12", "marketable_limit")]:
        d = summary[label]
        q, x, n = totals[k]
        if (
            q != d["executed_shares"]
            or n != d["issuer_months"]
            or not math.isclose(
                x * 50 / q, d["share_weighted_half_spread_cents"], abs_tol=1e-11
            )
        ):
            raise ValueError("spread totals differ")
    return len(df)


def check_valuation(panel):
    count = 0
    for row in panel.itertuples():
        # With the same explicit and terminal growth rates a growing perpetuity
        # gives a closed form independent of the production five-year bridge.
        per_share = row.reported_cash / row.shares
        if not math.isclose(
            per_share * 1.02 / (row.rate - 0.02), row.estimated_per_share, rel_tol=1e-10
        ):
            raise ValueError("DCF disagreement")
        if not np.isfinite(row.implied_growth):
            continue
        c = per_share
        pv = 0.0
        for year in range(1, 6):
            c *= 1 + row.implied_growth
            pv += c / (1 + row.rate) ** year
        pv += c * 1.02 / (row.rate - 0.02) / (1 + row.rate) ** 5
        if not math.isclose(pv, row.price, rel_tol=1e-9):
            raise ValueError("unreconciled reverse growth")
        count += 1
    return {"dcf": len(panel), "reverse": count}
