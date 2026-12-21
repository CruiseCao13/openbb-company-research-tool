"""Export the private valuation audit inputs without executing any study.

From the repository root, use python -m validation.review_reference
DATABASE DRIVERS VALUES DIRECTORY --diagnostics DIAGNOSTIC_JSON.
Keep the CSVs private. Issuer draws and triangular shocks are shared inputs.
"""
import argparse
import hashlib
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from research.core.finance import tail_loss

KEY = ["security_id", "day", "cik", "accession", "ticker"]
FIELDS = [
    "revenue", "operating_income", "cfo", "capex", "interest", "tax",
    "pretax", "gross_debt", "net_borrowing", "cash", "shares",
]


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def export(database, drivers, values, output, diagnostics=None):
    report = json.loads((values / "record.json").read_text())
    for name, source in [("verified.duckdb", database), ("drivers.parquet", drivers)]:
        if digest(source) != report["inputs_sha256"][name]:
            raise ValueError("source differs from the valuation run")
    estimates = pd.read_parquet(values / "estimates.parquet")
    estimates.insert(0, "idx", np.arange(1, len(estimates) + 1))
    estimates["history_accessions"] = estimates.history_accessions.map("|".join)
    links = estimates[["idx", *KEY]]
    if links.duplicated(KEY).any() or not links.day.lt("2022-01-01").all():
        raise ValueError("invalid valuation keys")
    output.mkdir(parents=True, exist_ok=False)

    def save(frame, name):
        frame.to_csv(output / (name + ".csv"), index=False, na_rep="NA",
                     float_format="%.17g")

    save(estimates, "estimates")
    for page in ["errors", "scenarios"]:
        x = pd.read_parquet(values / (page + ".parquet"))
        paired = x.merge(links, on=KEY, how="left", validate="many_to_one")
        if paired.idx.isna().any():
            raise ValueError("orphan outcome")
        save(paired, page)
    source = pd.read_parquet(drivers)
    cols = ["cik", "accession", "fiscal_start", "fiscal_end", "available_from",
            "censor_from", *FIELDS]
    save(source.loc[source.cik.isin(links.cik), cols], "statements")
    with duckdb.connect(str(database), read_only=True) as db:
        db.register("review_keys", links)
        prices = db.sql("""
            with preceding as (
                select k.idx, k.security_id, c.day
                from review_keys k join calendar c on c.day < k.day
                qualify row_number() over (partition by idx order by c.day desc) <= 253
            )
            select p.idx, p.day, d.archive_adjusted as price, f."Mkt-RF" as factor, f.rf
            from preceding p left join daily d using(day, security_id)
            left join ff_ff5_daily f on p.day=f.date order by p.idx,p.day
        """).df()
    save(prices, "market")
    # A separate historical marginal risk diagnostic on this new panel only.
    # Equal weights only within the same origin date. No simulated trading.
    standalone, joint = [], []
    returns = {}
    for idx, group in prices.groupby("idx"):
        p = group.price.to_numpy(dtype=float)
        if len(p) == 253 and np.isfinite(p).all() and (p > 0).all():
            returns[idx] = p[1:] / p[:-1] - 1
            standalone.append((idx, *tail_loss(returns[idx])))
    risk = pd.DataFrame(standalone, columns=["idx", "var95", "es95"])
    save(risk, "risk")
    for day, group in risk.merge(links, on="idx").groupby("day"):
        if len(group) < 2:
            continue
        portfolio = np.mean([returns[idx] for idx in group.idx], axis=0)
        joint.append((day, len(group), tail_loss(portfolio)[1], group.es95.mean()))
    save(pd.DataFrame(joint, columns=["day", "n", "joint", "bound"]), "joint")
    shocks = np.random.default_rng(report["seed"]).triangular(-1, 0, 1, report["draws"])
    save(pd.DataFrame({"shock": shocks}), "shocks")
    save(pd.DataFrame(report["driver_errors"]).T.rename_axis("field").reset_index(), "mae")
    save(pd.DataFrame([{k: v for k, v in report.items()
                        if isinstance(v, (int, float))}]), "summary")
    files = [values / (t + ".parquet") for t in ("estimates", "errors", "scenarios")]
    if diagnostics is not None:
        files.append(diagnostics)
        info = json.loads(diagnostics.read_text())
        saved = info["errors"]
        draws = np.random.default_rng(7402).integers(
            saved["issuers"], size=(10000, saved["issuers"])
        )
        save(pd.DataFrame(draws + 1), "issuer_draws")
        summary = {key: val for key, val in saved.items() if isinstance(val, (int, float))}
        for k in ["model", "flat"]:
            summary.update({k + "_" + name: v for name, v in saved[k].items()})
        for k in ["leave_one_issuer_out_range", "issuer_resample_p025_p975"]:
            summary[k + "_low"], summary[k + "_high"] = saved[k]
        save(pd.DataFrame([summary]), "concentration")
        save(pd.json_normalize(list(info["sensitivity"].values())).assign(
            path=list(info["sensitivity"])), "sensitivity")
    files += [values / "record.json", *sorted(output.glob("*.csv"))]
    (output / "manifest.json").write_text(json.dumps(
        {p.name: digest(p) for p in files} | report["inputs_sha256"], indent=2
    ) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database", "drivers", "values", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--diagnostics", type=Path)
    export(**vars(parser.parse_args()))
