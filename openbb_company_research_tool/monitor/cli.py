"""The CLI and Python API share Research and one database."""
import argparse
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import sys

from . import worker, store
from .service import Research, serve

COMMANDS = {"analyze":"get_company_snapshot", "events":"get_company_events",
            "risk":"get_risk_analysis", "valuation":"get_valuation", "verify":"get_verification",
            "quality":"get_data_quality","financials":"get_financial_statements","market":"get_market_data"}


def diagnostics(path, count):
    versions = {}
    for library in ("numpy", "pandas", "scipy", "mcp", "financetoolkit", "duckdb", "exchange-calendars"):
        try:
            versions[library] = version(library)
        except PackageNotFoundError:
            versions[library] = None
    return dict(python=sys.version.split()[0], versions=versions, database=path.is_file(),
                watchlist=count, execution=False)


def main(args):
    parser = argparse.ArgumentParser(prog="openbb-research")
    cli = parser.add_subparsers(required=True,dest="command")
    for name in COMMANDS:
        cli.add_parser(name).add_argument("ticker")
    cli.add_parser("compare").add_argument("tickers",nargs="+")
    cli.add_parser("doctor")
    cli.add_parser("companies")
    mon = cli.add_parser("monitor")
    mon.add_argument("operation",choices=["status","once","backup","restore"])
    mon.add_argument("--offline",action="store_true")
    mon.add_argument("--file",type=Path)
    server = cli.add_parser("mcp")
    server.add_argument("operation",choices=["serve"])
    server.add_argument("--allow-record",action="store_true",help="Enable append-only external decision records")
    machine = "--json" in args
    opts = parser.parse_args([x for x in args if x!="--json"])
    os.umask(0o077)
    try:
        root,path = worker.paths()
        service = Research(path,worker.config(),allow_record=getattr(opts,"allow_record",False))
        if opts.command=="monitor":
            if opts.operation=="once":
                result = worker.run(opts.offline)
                return 2 if result["status"]=="FAILED" else 0
            if opts.operation in ("backup","restore"):
                if not opts.file:
                    parser.error("specify --file")
                if opts.operation=="backup":
                    store.copy_verified(path,opts.file)
                else:
                    root.mkdir(parents=True,exist_ok=True,mode=0o700)
                    with store.locked(path):
                        store.copy_verified(opts.file,path)
                result = {"status":"VERIFIED"}
            else:
                result = worker.status()
        elif opts.command=="doctor":
            result = diagnostics(path, len(service.cfg["companies"]))
        elif opts.command=="mcp":
            serve(service)
            return 0
        elif not path.is_file() and opts.command != "companies":
            raise ValueError("no local snapshot database, run the example replay or monitor once")
        elif opts.command=="companies":
            result = service.list_companies()
        elif opts.command=="compare":
            result = service.compare_companies(opts.tickers)
        else:
            result = getattr(service,COMMANDS[opts.command])(opts.ticker)
        if not machine and opts.command=="analyze" and result.get("quote"):
            q,v = result["quote"],result["valuation"]
            print(f"{result['ticker']}  {result['company']['name']}   {result['status']} · {result['data_quality']}")
            volume = "n/a" if q["volume"] is None else f"{q['volume']:,}"
            print(f"{q['date']}   USD {q['close']:,.2f}   EOD   {volume} shares")
            if result.get("fiscal_period"):
                print(f"Fiscal period   {result['fiscal_period']}     Method   {v.get('method',v.get('reason'))}")
            else:
                print("Corporate valuation unavailable for this instrument or statement set.")
            for key in ("revenue","income","fcf","market_cap","enterprise_value"):
                value=result["field_inputs"].get(key)
                if value is not None:
                    print(f"{key:22} {value:20,.2f} USD")
            for key, item in result["risk"].get("checks",{}).items():
                value = "n/a"
                if item["value"] is not None:
                    is_rate = item["unit"] in {"decimal_return", "decimal_loss", "annual_volatility",
                                               "annual_decimal", "annualized_decimal"}
                    value = format(item["value"], ".2%" if is_rate else ".6g")
                print(f"{key:22} {value:>20}   {item['status']}")
            grid = v.get("equity_grid", {})
            if grid.get("status") == "SUCCESS":
                print("Conditional equity value in USD per share")
                print("Cost / growth " + "".join(f"{g:>10.0%}" for g in grid["assumptions"]["growth"]))
                for k, row in zip(grid["assumptions"]["equity_costs"], grid["usd_per_share"]):
                    print(f"{k:<14.0%}" + "".join(f"{price:>10.2f}" for price in row))
            print("Gaps  "+", ".join(result["missing"]))
            print("Historical observations only. Use --json for source and method detail.")
        else:
            print(json.dumps(result,indent=None if machine else 2,allow_nan=False))
        return 2 if result.get("status")=="FAILED" else 0
    except (OSError, ValueError, RuntimeError, store.sqlite3.Error, ImportError) as exc:
        print(store.encode(dict(status="FAILED",reason=type(exc).__name__,message=str(exc)[:180])))
        return 2
