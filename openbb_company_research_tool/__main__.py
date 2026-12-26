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


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("probability-capture", "probabilities", "probability-score", "probability-register", "probability-evaluate", "doctor", "monitor", "analyze", "valuation", "risk", "events", "compare",
                            "mcp", "quality", "companies", "financials", "market") or (
            args[:1] == ["verify"] and len(args)>1 and not args[1].startswith("-")):
        try:
            from .monitor.cli import main as monitored
        except ImportError as exc:
            print(json.dumps(dict(status="UNSUPPORTED", extra="monitor", missing=exc.name)))
            return 2
        return monitored(args)
    parser = argparse.ArgumentParser(description="OpenBB Company Research Tool",
                                     epilog="With the monitor extra, use probability-capture, probabilities, probability-score, probability-register, probability-evaluate, doctor, monitor, analyze, market, financials, risk, valuation, verify TICKER, events, compare, quality, companies or mcp.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("verify", help="read one return-risk/1 request from stdin")
    commands.add_parser("capabilities", help="list methods, units and comparison tolerances")
    commands.add_parser("schema", help="emit the verification request JSON Schema")
    for name in ("charts", "report"):
        sub = commands.add_parser(name, help=f"render study {name} from an aggregate JSON file")
        sub.add_argument("input", type=Path)
        sub.add_argument("--out", type=Path, required=True)
    opts = parser.parse_args(args)
    cmd = opts.command
    if cmd in {"charts", "report"}:
        from .presentation import render
        try:
            result = render(cmd, opts.input, opts.out)
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            parser.error(str(error))
        print(json.dumps(result))
        return 0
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
