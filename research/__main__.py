"""One offline research entry point: status and frozen experiment replay."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXP004 = ROOT / "research" / "experiments" / "exp004"


def status():
    """Report committed historical evidence, never a live signal."""
    result = json.loads((EXP004 / "results.json").read_text())
    active = result["replay"]["models"]["active"]
    blockers = sorted({
        reason for item in result["preflight"]["symbols"].values()
        for reason in item["blockers"]
    })
    return {
        "scope": "published retrospective EXP-004 evidence; not current market data",
        "action": "NO_ACTION",
        "execution_allowed": False,
        "protocol": result["protocol"],
        "symbols": result["symbol_order"],
        "days": result["replay"]["days"],
        "post_rebalance_breach_days": active["breach_counts"]["post"],
        "close_updated_breach_days": active["breach_counts"]["updated"],
        "external_status": result["external_status"],
        "blockers": blockers,
    }


def outside_checkout(value):
    path = Path(value).expanduser().resolve()
    if path.is_relative_to(ROOT.resolve()):
        raise argparse.ArgumentTypeError("private inputs and outputs must be outside checkout")
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="show published research status (not a signal)")
    run = commands.add_parser("replay", help="run the original frozen EXP-004")
    run.add_argument("--snapshot", required=True, type=outside_checkout)
    run.add_argument("--external", type=outside_checkout)
    run.add_argument("--output", required=True, type=outside_checkout)
    run.add_argument("--verify", action="store_true", help="require exact published aggregates")
    args = parser.parse_args(argv)
    if args.command == "status":
        print(json.dumps(status(), indent=2))
        return 0
    if args.verify and args.external is None:
        parser.error("--verify requires the original external capture")
    if not args.snapshot.is_dir() or (args.external and not args.external.is_dir()):
        parser.error("input directories must exist")
    if args.output.exists():
        parser.error("output directory must be new")
    for source in (args.snapshot, args.external):
        if source and args.output.is_relative_to(source):
            parser.error("output must not be inside an evidence input directory")
    from research.experiments.exp004.__main__ import experiment
    experiment(args.snapshot, args.output, args.external)
    result = json.loads((args.output / "results.json").read_text())
    if result.get("action") != "NO_ACTION" or result.get("execution_allowed") is not False:
        raise RuntimeError("unexpected action in offline replay")
    if args.verify:
        for name in ("results.json", "synthetic.json"):
            if (args.output / name).read_bytes() != (EXP004 / name).read_bytes():
                raise RuntimeError(f"published aggregate mismatch: {name}")
    print(json.dumps({"action": "NO_ACTION", "execution_allowed": False,
                      "published_aggregates_verified": args.verify}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
