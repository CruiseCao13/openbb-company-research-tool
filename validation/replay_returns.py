"""Opt-in 2020 AAPL/MSFT cross-check. Read an existing archive, emit aggregates only."""
import argparse
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess

import duckdb
import exchange_calendars as xc

from validation.return_reference import r_reference


def source_tables(db, root, manifest):
    for name in ("prices", "dividend_events", "split_events"):
        key = f"yahoo-finance-data/stock_{name}.parquet"
        path = root / key
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != manifest[key]["sha256"]:
            raise ValueError(f"manifest mismatch for {name}")
        db.read_parquet(str(path)).create_view(name)


def inputs(db, symbol, sessions):
    def rows(table, field):
        # Identifiers are literals in the three calls below.
        values = db.execute(f"""select report_date, {field} from {table}
            where symbol = ? and report_date between ? and ? order by report_date""",
            [symbol, sessions[0], sessions[-1]]).fetchall()
        by_day = {str(day): value for day, value in values}
        if len(by_day) != len(values) or not set(by_day).issubset(sessions):
            raise ValueError(f"duplicate or off-calendar {table}")
        return by_day

    prices = rows("prices", '"close"')
    divs = rows("dividend_events", "amount")
    splits = rows("split_events", "split_factor")
    factors = {day: float(Fraction(value.replace(":", "/"))) for day, value in splits.items()}
    if list(prices) != sessions or any(not (value > 0) for value in divs.values()):
        raise ValueError("incomplete schedule or invalid distribution")
    if len(divs) != 4 or factors != ({"2020-08-31": 4.0} if symbol == "AAPL" else {}):
        raise ValueError("event count or split changed from this reference capture")
    adjusted, nominal = [], []
    for day, price in prices.items():
        # The capture is split-adjusted through this window. Reconstruct a
        # mechanically equivalent basis, never attribute it to a second source.
        multiplier = math.prod(r for d, r in factors.items() if d > day)
        dividend = float(divs.get(day, 0))
        adjusted.append(dict(date=day, close=float(price), dividend=dividend, split_ratio=1))
        nominal.append(dict(date=day, close=float(price)*multiplier, dividend=dividend*multiplier,
                            split_ratio=factors.get(day, 1)))
    return adjusted, nominal


def installed(request):
    exe = shutil.which("cresearch")
    if not exe:
        raise RuntimeError("place the installed calculation CLI on PATH")
    proc = subprocess.run([exe, "verify"], input=json.dumps(request, allow_nan=False), text=True,
                          capture_output=True, check=True, timeout=60)
    result = json.loads(proc.stdout)
    if result["status"] != "SUCCESS" or result["data_quality"] != "LIMITED":
        raise ValueError("unexpected computation or data quality status")
    return result


def compare(db, symbol, sessions):
    adjusted, nominal = inputs(db, symbol, sessions)
    fixed = dict(expected_sessions=sessions, annual_rf=.02, annual_target=0, periods_per_year=252,
                 confidence=.95, frequency="daily",
                 source="Yahoo archive. Single upstream, rounded cash distributions.")
    direct = installed(dict(**fixed, observations=adjusted, basis="split_adjusted"))
    raw = dict(**fixed, observations=nominal, basis="raw")
    reference = r_reference(raw)
    if set(reference) != set(direct["metrics"]):
        raise ValueError("R and CLI metric sets differ")
    claims = {}
    for key, result in direct["metrics"].items():
        definition = {k: result[k] for k in ("method", "unit", "formula_version")}
        claims[key] = dict(**definition, parameters=dict(result["parameters"], basis="raw"),
                           value=reference[key])
    replay = installed(dict(**raw, claims=claims))
    if set(reference) != set(replay["comparisons"]):
        raise ValueError("incomplete comparison")
    for key, check in replay["comparisons"].items():
        if check["status"] != "MATCH" or not math.isclose(
            direct["metrics"][key]["value"], replay["metrics"][key]["value"],
            abs_tol=check["absolute_tolerance"], rel_tol=check["relative_tolerance"]
        ):
            raise ValueError(f"comparison failed for {symbol} {key}")
    events = replay["diagnostics"]["actions"]["events"]
    event_dates = [r["date"] for r in nominal if r["split_ratio"] != 1 or r["dividend"]]
    if [e["date"] for e in events] != event_dates:
        raise ValueError("incomplete event ledger")
    for e in events:
        if not math.isclose(e["interval_return"], e["price_return"] + e["cash_return"],
                            abs_tol=1e-13, rel_tol=2e-12):
            raise ValueError("event cash reconciliation failed")
    return dict(observations=len(sessions), events=len(events), formula_matches=len(reference),
                data_quality=replay["data_quality"], input_digest=replay["input_digest"],
                difference={k: v["difference"] for k, v in replay["comparisons"].items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    args = parser.parse_args()
    sessions = xc.get_calendar("XNYS", start="2020-01-02", end="2020-12-31").sessions
    days = [str(x.date()) for x in sessions]
    with duckdb.connect(config={"threads": 2, "memory_limit": "600MB"}) as db:
        source_tables(db, args.archive, json.loads(args.manifest.read_text()))
        summary = {ticker: compare(db, ticker, days) for ticker in ("AAPL", "MSFT")}
    print(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
