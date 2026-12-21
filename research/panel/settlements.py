"""Retrospective SEC exit entitlements. Never feed ex-post documents into predictors.

Amounts refer to one eligible old public common share, excluding special holders,
dissenters, withholding and fees. Effective date is not cash receipt date.
An old symbol is a label. It is never used alone to join prices.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

SOURCE_HASH = "9447b6934cc3de0425a147d387244b6b2e276a6517a49e0f8a8ec50c028ad2e9"


def digest(b):
    return hashlib.sha256(b).hexdigest()


def load_sources(metadata: Path, raw: Path):
    """Authenticate reviewed transcriptions and the original SEC response bodies."""
    body = metadata.read_bytes().replace(b"\r\n", b"\n")
    if digest(body) != SOURCE_HASH:
        raise ValueError("changed transcription requires review")
    rows = list(csv.DictReader(body.decode().splitlines()))
    for row in rows:
        doc = (raw / digest(row["url"].encode())).read_bytes()
        if digest(doc) != row["sha256"]:
            raise ValueError("SEC document hash mismatch")
        text = " ".join(
            html.unescape(re.sub("<[^>]*>", " ", doc.decode(errors="replace"))).split()
        )
        if any(a not in text for a in row["anchor"].split("|")):
            raise ValueError("unmatched SEC text")
    # EK and WIN require both a confirmed plan and a subsequent notice
    # proving that the plan came into effect. A plan alone is never a payout.
    plans = {r["security_id"]: r for r in rows if r["kind"] == "plan_only"}
    terms = []
    for row in rows:
        if row["kind"] == "plan_only":
            continue
        plan = plans.get(row["security_id"])
        terms.append(
            {**row, "supporting_plan_accession": plan["accession"] if plan else None}
        )
    return terms


@dataclass(frozen=True)
class Mark:
    old_security_id: str
    day: date
    raw_usd_close: float
    source_sha256: str
    verified_identity_price_units: bool = False
    verified_eligible_and_actions_reconciled: bool = False
    special_entitled: bool | None = None


def gross_exit_return(term: dict, prior_session: date | None, mark: Mark | None):
    """Gross entitlement / raw previous close - 1. No assumed liquidation price.

    Stock or mixed exits require fully valued successor positions, fractional
    cash, elections and basis reconciliation. They remain blocked here.
    """
    if term["kind"] not in ("cash", "no_distribution") or not term["cash_usd"]:
        return None
    effective = date.fromisoformat(term["effective"])
    if (
        mark is None
        or prior_session is None
        or mark.day != prior_session
        or not 0 < (effective - prior_session).days <= 7
        or mark.old_security_id != term["security_id"]
        or mark.verified_identity_price_units is not True
        or mark.verified_eligible_and_actions_reconciled is not True
        or not re.fullmatch("[0-9a-f]{64}", mark.source_sha256)
        or not math.isfinite(mark.raw_usd_close)
        or mark.raw_usd_close <= 0
    ):
        return None
    cash = float(term["cash_usd"])
    if (
        not math.isfinite(cash)
        or cash < 0
        or (cash == 0) != (term["kind"] == "no_distribution")
    ):
        return None
    if term["special_usd"]:
        if (
            term["record_day"] != mark.day.isoformat()
            or type(mark.special_entitled) is not bool
        ):
            return None
        if mark.special_entitled:
            cash += float(term["special_usd"])
    return cash / mark.raw_usd_close - 1


def audit(
    db: Path,
    metadata: Path,
    raw: Path,
    private_out: Path,
    summary_out: Path,
    *,
    reviewed: tuple[Mark, ...] = (),
):
    """Use only independently reviewed old-share marks if supplied by the caller.

    The CLI is coverage-only because the local panel has no such attestations.
    Each supplemental mark must reference its own private source by SHA-256.
    """
    reviewed_by_id = {m.old_security_id: m for m in reviewed}
    if len(reviewed_by_id) != len(reviewed):
        raise ValueError("conflicting marks")
    terms = load_sources(metadata, raw)
    cases = []
    with duckdb.connect(str(db), read_only=True) as con:
        for t in terms:
            effective = date.fromisoformat(t["effective"])
            prior = con.execute(
                "SELECT MAX(day) FROM calendar WHERE day < ?", [effective]
            ).fetchone()[0]
            candidates = con.execute(
                """
            SELECT d.security_id, d.px_close, d.archive_close
            FROM daily d
            WHERE d.day=? AND d.ticker=? AND d.security_id IN (
              SELECT security_id FROM identities
              WHERE cik=? AND NOT collision AND NOT ambiguous AND eligible_date
              AND available_after < ? AND start_date <= ? AND (end_date IS NULL OR end_date>=?)
            )""",
                [
                    prior,
                    t["legacy_symbol"],
                    t["security_id"].split("-")[1],
                    prior,
                    prior,
                    prior,
                ],
            ).fetchall()
            # Even overlapping feeds are not proof of independent sourcing or
            # the old common share class. Never auto-promote a candidate.
            observed = [
                c
                for c in candidates
                if any(p is not None and math.isfinite(p) and p > 0 for p in c[1:])
            ]
            status = (
                "no_candidate_spell"
                if not candidates
                else ("no_close" if not observed else "needs_verification")
            )
            mark = reviewed_by_id.get(t["security_id"])
            if mark is not None:
                original = raw / mark.source_sha256
                if (
                    not re.fullmatch("[0-9a-f]{64}", mark.source_sha256)
                    or not original.is_file()
                    or digest(original.read_bytes()) != mark.source_sha256
                ):
                    raise ValueError("price evidence unavailable")
            cases.append(
                {
                    **t,
                    "prior_session": prior,
                    "candidate_prices": json.dumps(observed, default=str),
                    "price_status": status,
                    "mark_sha256": mark.source_sha256 if mark else None,
                    "mark_close": mark.raw_usd_close if mark else None,
                    "gross_exit_return": gross_exit_return(t, prior, mark),
                }
            )
    frame = pd.DataFrame(cases)
    frame["gross_exit_return"] = frame["gross_exit_return"].astype("Float64")
    frame.to_parquet(private_out, index=False)
    summary = {
        "scope": "Retrospective old common share terms only. No payment receipts, trade signals or extrapolation.",
        "source_sha256": SOURCE_HASH,
        "sec_filings_verified": len(cases)
        + int(frame.supporting_plan_accession.count()),
        "old_securities": len(cases),
        "outcomes": dict(Counter(frame.kind)),
        "panel_previous_session_price_status": dict(Counter(frame.price_status)),
        "computed_returns": int(frame.gross_exit_return.count()),
        "missing_returns": int(frame.gross_exit_return.isna().sum()),
        "special_dividend_record_dates": int((frame.record_day != "").sum()),
    }
    summary_out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("db", "metadata", "raw", "private_out", "summary_out"):
        parser.add_argument("--" + name.replace("_", "-"), type=Path, required=True)
    print(audit(**vars(parser.parse_args())))
