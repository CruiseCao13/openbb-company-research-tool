"""Standard input is the only data channel for the offline verification command."""
import argparse
import json
from pathlib import Path
import sys

from . import __version__, list_capabilities, request_schema, verify_returns


def _object(pairs):
    if len(pairs) != len(dict(pairs)):
        raise ValueError("duplicate JSON field")
    return dict(pairs)


def _invalid_number(value):
    raise ValueError("non-finite JSON number")


def _legacy():
    installed = Path(__file__).resolve().parent / "_reports"
    scripts = installed if installed.is_dir() else installed.parent.parent / "scripts"
    sys.path.insert(0, str(scripts))
    try:
        from company_research_tool import main as report
    except (ImportError, SystemExit) as error:
        raise SystemExit("Legacy reports require openbb-company-research-tool[legacy]") from error
    return report()


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("doctor", "monitor", "analyze", "valuation", "risk", "events", "compare",
                            "snapshot", "mcp", "quality", "companies", "financials", "market") or (
            args[:1] == ["verify"] and len(args)>1 and not args[1].startswith("-")):
        try:
            from .monitor.cli import main as monitored
        except ImportError as exc:
            print(json.dumps(dict(status="UNSUPPORTED", extra="monitor", missing=exc.name)))
            return 2
        return monitored(args)
    if args and args[0] not in ("verify", "capabilities", "schema", "--help", "-h", "--version"):
        return _legacy()
    parser = argparse.ArgumentParser(description="Offline financial calculation verification",
                                     epilog="Monitor extra: doctor, monitor, analyze, risk, valuation, events, compare, snapshot, mcp. Legacy ticker arguments require the legacy extra.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("verify", help="read one return-risk/1 request from stdin")
    commands.add_parser("capabilities", help="list methods, units and comparison tolerances")
    commands.add_parser("schema", help="emit the verification request JSON Schema")
    cmd = parser.parse_args(args).command
    if cmd == "capabilities":
        result = list_capabilities()
    elif cmd == "schema":
        result = request_schema()
    else:
        try:
            data = json.load(sys.stdin, object_pairs_hook=_object, parse_constant=_invalid_number)
            result = verify_returns(data)
        except (ValueError, RecursionError):
            result = dict(status="INVALID_INPUT", data_quality="INVALID",
                          diagnostics={"reason": "invalid JSON, duplicate field or nonfinite number"})
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 2 if result.get("status") in ("INVALID_INPUT", "INSUFFICIENT_DATA") else 0


if __name__ == "__main__":
    sys.exit(main())
