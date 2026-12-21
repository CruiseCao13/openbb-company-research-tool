"""Describe returned history without claiming calendar or adjustment verification."""
from datetime import date
import math


def record_history_scope(payload, requested_range, price_basis):
    rows = payload["price_history"]
    payload["metadata"]["price_history_scope"] = {
        "contract_version": "observed-history-v1",
        "requested_range": requested_range,
        "returned_count": len(rows),
        "first_date": rows[0]["date"] if rows else None,
        "last_date": rows[-1]["date"] if rows else None,
        "price_basis": price_basis,
        "calendar_verified": False,
        "adjustment_verified": False,
    }


def history_errors(rows):
    if not rows:
        return ["price_history_empty"]
    errors = []
    previous = None
    for row in rows:
        raw = row.get("date")
        try:
            parsed = date.fromisoformat(raw)
            if parsed.isoformat() != raw:
                raise ValueError("noncanonical date")
            if previous is not None and parsed <= previous:
                errors.append("price_history_duplicate_or_unordered_date")
            previous = parsed
        except (TypeError, ValueError):
            errors.append("price_history_invalid_date")
        value = row.get("close")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            errors.append("price_history_invalid_close")
    return sorted(set(errors))
