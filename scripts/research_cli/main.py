"""Private JSON transport for the Rust CLI. One request per process."""
import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from inputs import Blocked, DEFAULT_DAY, Inputs, LOCK, check


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["doctor", "status", "backtest", "events", "replay",
                                            "analyze", "compare", "valuation", "decision"])
    parser.add_argument("symbols", nargs="*")
    parser.add_argument("--data")
    parser.add_argument("--verify-r", action="store_true")
    parser.add_argument("--as-of")
    return parser.parse_args()


def as_json(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if hasattr(value, "item"):
        return value.item()
    raise TypeError(type(value).__name__)


def request(args, result):
    src = Inputs(args.data)
    result["input_sha256"] = src.hashes
    task = args.command
    if task == "doctor":
        result["environment"] = src.doctor()
        return
    if task == "status":
        result["status"] = src.status()
        return
    src.activate()
    if task == "events":
        from timing import run
        result["events"] = run(src, args.verify_r)
        return
    if task == "backtest" and not args.symbols:
        from archive import backtest
        result["backtest"] = backtest(src, args.verify_r)
        return
    day = args.as_of or DEFAULT_DAY
    check(re.fullmatch(r"\d{4}-\d{2}-\d{2}", day), "Use YYYY-MM-DD")
    try:
        date.fromisoformat(day)
    except ValueError:
        raise Blocked("Invalid calendar date") from None
    symbols = [s.upper() for s in args.symbols]
    check(all(re.fullmatch(r"[A-Z][A-Z0-9.-]{0,11}", s) for s in symbols)
          and len(set(symbols)) == len(symbols), "Use distinct listed symbols")
    result["as_of"] = day
    if task == "backtest":
        from archive import evaluate_one
        result["evaluation"] = evaluate_one(src, symbols[0], day)
        result["limited"] = "withheld" in result["evaluation"]
        return
    if task == "replay":
        from archive import replay
        result["companies"] = [replay(src, symbols[0], day)]
    else:
        from company import run
        result["companies"] = run(src, symbols, day)
    result["limited"] = any(c["judgment"]["state"] == "INSUFFICIENT" for c in result["companies"])


def main():
    args = parse_args()
    result = dict(schema=1, command=args.command, mode="historical", current_feed=False,
                  engine=LOCK["base"], default_as_of=DEFAULT_DAY, policy="paired-log-tv-v1",
                  timestamp_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  execution_allowed=False, action="NO_ACTION", scientifically_validated=False)
    try:
        request(args, result)
        print(json.dumps(result, default=as_json, allow_nan=False, separators=(",", ":")))
        return 3 if result.get("limited") else 0
    except Blocked as exc:
        message, code = str(exc), 3
    except (OSError, ImportError, ValueError, KeyError, ArithmeticError, TypeError) as exc:
        message, code = "Input or kernel contract failed (" + type(exc).__name__ + ")", 4
    print(json.dumps(dict(command=args.command, error=message, execution_allowed=False,
                          action="NO_ACTION", schema=1)))
    return code


if __name__ == "__main__":
    sys.exit(main())
