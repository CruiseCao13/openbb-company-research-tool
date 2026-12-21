"""Lossless, private CSV bridge for the sealed two-sleeve decision ledger.

From the repository root run
    python validation/review_ledger.py LOCKED_JSON_FOLDER NEW_PRIVATE_FOLDER
    Rscript --vanilla validation/review_ledger.R NEW_PRIVATE_FOLDER
No market, future labels, trading code or Python decision arithmetic is loaded.
"""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

ACTIONS = ("buy", "hold", "reduce", "sell", "wait", "market")
CASE = ("add_weight", "reduce_fraction", "one_way_bps", "participation_cap",
        "uncertainty_margin", "probability_radius")
METRICS = ("expected_return", "expected_log_utility", "assumed_loss_mass",
           "mean_loss_below_principal", "worst_loss", "scenario_sd",
           "loss_vs_wait", "market_gap", "opportunity_cost", "budget_scale_ceiling")


def records(folder):
    manifest = json.loads((folder / "lock.json").read_bytes())
    files = manifest["records"]
    if not files or len(files) != manifest["origins"] or manifest["action"] != "NO_ACTION":
        raise ValueError("invalid lock")
    for index, (name, digest) in enumerate(sorted(files.items()), 1):
        if not re.fullmatch(r"origin-[0-9]+\.json", name):
            raise ValueError("unexpected lock member")
        raw = (folder / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("unsealed decision")
        item = json.loads(raw)
        case, record = item["case"], item["record"]
        if not (
            record["as_of"] == case["as_of"]
            and record["action"] == "NO_ACTION" and record["execution_allowed"] is False
            and case["assumptions_source"] == manifest["policy_sha256"]
            and set(record["alternatives"]) == set(ACTIONS)
            and set(case["current"]) == {case["issue"], case["benchmark"]}
            and set(case["stress"]) == {"gap", "illiquidity"}
        ):
            raise ValueError("unsupported action, policy or sleeve")
        yield index, case, record


def export(folder, dest):
    tables = {key: [] for key in ("inputs", "returns", "blocks", "actions", "limits")}
    for i, c, r in records(folder):
        stock, market = c["issue"], c["benchmark"]
        b = c["budgets"]
        inputs = {k: c[k] for k in CASE} | {k: v for k, v in b.items() if not isinstance(v, dict)}
        for name, sleeve in (("stock", stock), ("market", market)):
            inputs["initial_" + name] = c["current"][sleeve]
            for kind in ("max_weight", "max_es_contribution"):
                inputs[kind + "_" + name] = b[kind][sleeve]
            for stress in ("gap", "illiquidity"):
                inputs[stress + "_" + name] = c["stress"][stress][sleeve]
        tables["inputs"].append(dict(idx=i, observed=c["observed_on"], decision=c["as_of"],
                                     volume=c["median_dollar_volume"][stock], **inputs))
        for day, x, y in zip(c["sessions"], c["daily_returns"][stock],
                             c["daily_returns"][market], strict=True):
            tables["returns"].append(dict(idx=i, day=day, stock=x, market=y))
        for j, block in enumerate(c["scenarios"], 1):
            key = block["name"]
            tables["blocks"].append(dict(
                idx=i, j=j, p=block["probability"], saved_p=r["scenario_weights"][key],
                stock=block["returns"][stock], market=block["returns"][market], cash=block["cash"],
                **{"net_" + a: r["alternatives"][a]["scenario_returns"][key] for a in ACTIONS},
            ))
        for name, row in r["alternatives"].items():
            funding = row["funding"]
            expected = {k: row[k] for k in METRICS}
            for scope, risk in (("post", row["post_cost_risk"]), ("all", row["all_in_loss"])):
                for tag in ("joint_es", "bound_es"):
                    expected[scope + "_" + tag] = risk[tag]
            tables["actions"].append(dict(
                idx=i, action=name, stock=row["weights"][stock], market=row["weights"][market],
                cost=funding["assumed_cost"], turnover=funding["turnover"], cash=funding["residual_cash"],
                post_stock=funding["post_cost_weights"][stock], post_market=funding["post_cost_weights"][market],
                lower=row["mean_sensitivity"][0], upper=row["mean_sensitivity"][1],
                **expected, **row["budget_counts"],
            ))
            for key, usage in row["budget_usage"].items():
                label = key.replace(stock, "stock").replace(market, "market")
                tables["limits"].append(dict(idx=i, action=name, label=label, **usage))
    dest.mkdir(parents=True, exist_ok=False)
    for name, rows in tables.items():
        with (dest / (name + ".csv")).open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    files = [folder / "lock.json", *sorted(dest.glob("*.csv"))]
    (dest / "manifest.json").write_text(json.dumps({
        path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in files
    }, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("dest", type=Path)
    export(**vars(parser.parse_args()))
