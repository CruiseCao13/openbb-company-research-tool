"""Classify existing private WRDS demo bytes. Write aggregate QA only."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path


def inspect_capture(folder):
    log = {r["id"]: r for r in json.loads((folder / "log.json").read_text())}
    for key, row in log.items():
        if row["http_status"] == 200:
            raw = (folder / key).read_bytes()
            if hashlib.sha256(raw).hexdigest() != row["sha256"]:
                raise ValueError(f"changed response: {key}")
    raw = (folder / "demo_extract").read_text()
    (block,) = re.findall(r"<pre>(.*?)</pre>", raw, re.DOTALL)
    header, *body = [s.split() for s in block.splitlines() if s.strip()]
    required = [
        "PERMNO",
        "DATE",
        "COMNAM",
        "TICKER",
        "SHRCD",
        "TSYMBOL",
        "PRC",
        "SHROUT",
        "DLSTCD",
        "DISTCD",
        "NMSIND",
        "vwretd",
    ]
    if header != required:
        raise ValueError("unexpected layout")
    by_id = defaultdict(set)
    delisting_codes = 0
    distribution_codes = 0
    mapped = defaultdict(set)
    for fields in body:
        identifier, dt = fields[:2]
        ticker = fields[-9]
        price = float(fields[-6])
        if not identifier.isdigit() or not price or dt in by_id[identifier]:
            raise ValueError("bad identity, price or duplicate")
        by_id[identifier].add(datetime.strptime(dt, "%Y%m%d").date())
        mapped[identifier].add(ticker)
        delisting_codes += int(fields[-4] != ".")
        distribution_codes += int(fields[-3] != ".")
    dates = set.union(*by_id.values())
    summary = (folder / "wrds_demo").read_text()
    declared = int(re.search(r"(\d+) observations", summary)[1])
    return {
        "source": "WRDS public CRSP monthly example",
        "frequency": "monthly",
        "fields": header,
        "advertised_rows": declared,
        "observed_rows": len(body),
        "row_count_agrees": declared == len(body),
        "distinct_permnos": len(by_id),
        "distinct_dates": len(dates),
        "first": min(dates).isoformat(),
        "last": max(dates).isoformat(),
        "rows_with_delisting_code": delisting_codes,
        "rows_with_distribution_code": distribution_codes,
        "security_ids_with_symbol_change": sum(len(v) > 1 for v in mapped.values()),
        "has_delisting_return": "DLRET" in header,
        "has_individual_return": "RET" in header,
        "has_volume": "VOL" in header,
        "has_company_identifier": "PERMCO" in header,
        "sep_status": log["sep_demo"]["http_status"],
        "sep_service_error": log["sep_demo"].get("service_error"),
        "evidence_status": "EXCLUDED_DEMO",
        "verified_independent_pair": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    result = inspect_capture(parser.parse_args().folder)
    print(json.dumps(result, indent=2))
