"""One offline research entry point: status, historical assessment and frozen replay."""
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
    import sys
    args = sys.argv[1:] if argv is None else argv
    if args[:1] in (["verify"], ["capabilities"], ["schema"]) or not EXP004.is_dir():
        from openbb_company_research_tool.__main__ import main as offline
        return offline(args)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="show published research status (not a signal)")
    review = commands.add_parser("review", help="compare offline assumptions, always NO_ACTION")
    review.add_argument("--bundle", type=outside_checkout, required=True)
    review.add_argument("--data", type=outside_checkout, required=True)
    review.add_argument("--snapshot", type=outside_checkout)
    review.add_argument("--output", type=outside_checkout, required=True)
    valuation = commands.add_parser("valuation", help="unverified dated cash-flow research")
    valuation.add_argument("--snapshot", type=outside_checkout, required=True)
    valuation.add_argument("--drivers", type=outside_checkout, required=True)
    valuation.add_argument("--output", type=outside_checkout, required=True)
    integrity = commands.add_parser("integrity", help="replay the historical panel follow-up")
    integrity.add_argument("--snapshot", type=outside_checkout, required=True)
    integrity.add_argument("--output", type=outside_checkout, required=True)
    panel = commands.add_parser("panel", help="audit the private historical US panel")
    panel.add_argument("--database", type=outside_checkout, required=True)
    panel.add_argument("--output", type=outside_checkout, required=True)
    panel.add_argument("--sha256", help="independently checked digest for a rebuilt capture")
    run = commands.add_parser("replay", help="run the original frozen EXP-004")
    assess = commands.add_parser("assess", help="connect financial, market, liquidity and risk evidence")
    for cmd in (run, assess):
        cmd.add_argument("--snapshot", required=True, type=outside_checkout)
        cmd.add_argument("--external", type=outside_checkout)
        cmd.add_argument("--output", required=True, type=outside_checkout)
    assess.add_argument("--review-risk", action="store_true", help="compare fixed risk reserve scenarios offline")
    run.add_argument("--verify", action="store_true", help="require exact published aggregates")
    args = parser.parse_args(argv)
    if args.command in {"review", "valuation"}:
        sources = ([args.drivers.parent, args.snapshot] if args.command == "valuation"
                   else [args.bundle, args.data, args.snapshot])
        if args.output.exists() or any(args.output.is_relative_to(p) for p in sources if p):
            parser.error("use a fresh output directory outside the input directories")
        if args.command == "valuation":
            from research.valuation import evaluate as value
            result = value(args.snapshot, args.drivers, args.output)
            result["validation"] = "UNVERIFIED"
        else:
            from research.decision import review as compare_actions
            result = compare_actions(args.bundle, args.data, args.snapshot)
            args.output.mkdir(parents=True)
        with (args.output / "record.json").open("x") as f:
            json.dump(result, f, indent=2, allow_nan=False)
        print(json.dumps({"action": "NO_ACTION", "execution_allowed": False,
                          "status": result.get("validation", result.get("status"))}))
        return 2 if result.get("status") == "BLOCKED" else 0
    if args.command == "integrity":
        from research.panel.integrity.run import run as audit_panel
        return audit_panel(args.snapshot, args.output)
    if args.command == "panel":
        from research.panel.replay import replay
        return replay(args)
    if args.command == "status":
        print(json.dumps(status(), indent=2))
        return 0
    if args.command == "replay" and args.verify and args.external is None:
        parser.error("--verify requires the original external capture")
    if not args.snapshot.is_dir() or (args.external and not args.external.is_dir()):
        parser.error("input directories must exist")
    if args.output.exists():
        parser.error("output directory must be new")
    for source in (args.snapshot, args.external):
        if source and args.output.is_relative_to(source):
            parser.error("output must not be inside an evidence input directory")
    if args.command == "assess":
        from research.legacy.replay import evaluate
        result = evaluate(args.snapshot, args.external, args.output, review_risk=args.review_risk)
        print(json.dumps({"asof": result["asof"], "action": result["action"],
                          "execution_allowed": False, "diagnostic": result["activity_diagnostic"],
                          "flags": {s: row["flags"] for s, row in result["companies"].items()}}, indent=2))
        return 0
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
