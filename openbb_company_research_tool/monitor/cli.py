"""The existing console scripts and Python API share Research and one database."""
import argparse
from contextlib import closing
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys

from . import worker, store
from .service import Research, serve

COMMANDS = {"analyze":"get_company_snapshot", "snapshot":"get_company_snapshot", "events":"get_company_events",
            "risk":"get_risk_analysis", "valuation":"get_valuation", "verify":"get_verification",
            "quality":"get_data_quality","financials":"get_financial_statements","market":"get_market_data"}
ALL = set(COMMANDS) | {"monitor","doctor","mcp","compare","companies"}


def main(args):
    parser = argparse.ArgumentParser(prog="openbb-research")
    cli = parser.add_subparsers(required=True,dest="command")
    for name in COMMANDS:
        cli.add_parser(name).add_argument("ticker")
    cli.add_parser("compare").add_argument("tickers",nargs="+")
    cli.add_parser("doctor")
    cli.add_parser("companies")
    mon = cli.add_parser("monitor")
    mon.add_argument("operation",choices=["start","stop","status","once","backup","restore"])
    mon.add_argument("--offline",action="store_true")
    mon.add_argument("--rounds",type=int,choices=(1,2),default=1)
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
                worker.run(opts.rounds,opts.offline)
                return 0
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
                result = worker.control(opts.operation)
        elif opts.command=="doctor":
            result = dict(python=sys.version.split()[0],versions={k:version(k) for k in
                          ("mcp","financetoolkit","duckdb","exchange-calendars","pandas","numpy")},
                          database=path.is_file(),watchlist=len(service.cfg["companies"]),execution=False)
        elif opts.command=="mcp":
            serve(service)
            return 0
        elif opts.command=="companies":
            result = service.list_companies()
        elif opts.command=="compare":
            result = service.compare_companies(opts.tickers)
        else:
            result = getattr(service,COMMANDS[opts.command])(opts.ticker)
        if not machine and opts.command=="analyze" and result.get("quote"):
            q,v = result["quote"],result["valuation"]
            print(f"{result['ticker']}  {result['company']['name']}   {result['status']} · {result['data_quality']}")
            print(f"{q['date']}   USD {q['close']:,.2f}   EOD   {q['volume'] or 0:,} shares")
            print(f"Fiscal period   {result['fiscal_period']}     Method   {v.get('method',v.get('reason'))}")
            for key in ("revenue","income","fcf","market_cap","enterprise_value"):
                value=result["field_inputs"].get(key)
                if value is not None:
                    print(f"{key:22} {value:20,.2f} USD")
            for key, item in result["risk"].get("checks",{}).items():
                value = "n/a" if item["value"] is None else f"{item['value']:.6g}"
                print(f"{key:22} {value:>20}   {item['status']}")
            print("Gaps  "+", ".join(result["missing"]))
            print("Historical observations only. Use --json for source and method detail.")
        else:
            print(json.dumps(result,indent=None if machine else 2,allow_nan=False))
        return 2 if result.get("status")=="FAILED" else 0
    except (OSError, ValueError, RuntimeError, store.sqlite3.Error, ImportError) as exc:
        print(store.encode(dict(status="FAILED",reason=type(exc).__name__,message=str(exc)[:180])))
        return 2
