"""Observed-history validation using the existing Pydantic v2 dependency."""
from datetime import date
from decimal import Decimal
import math
from numbers import Real
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

HISTORY_CONTRACT_VERSION = "observed-history-v2"
MIN_OBSERVATIONS = 2
# Heuristic for attempting another source, not an exchange-calendar assertion.
SHORT_HISTORY_OBSERVATIONS = 1000
PositivePrice = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]
NonnegativeNumber = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
FiniteNumber = Annotated[float, Field(strict=True, allow_inf_nan=False)]


def provider_number(value):
    """Accept numeric values and vendor numeric strings; never coerce booleans."""
    if isinstance(value, bool) or not isinstance(value, (Real, Decimal, str)):
        return None
    try:
        # FiniteNumber's constraints are applied by Pydantic to observed rows.
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return number if math.isfinite(number) else None


class PriceObservation(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")
    date: str
    close: PositivePrice
    volume: NonnegativeNumber | None = None
    open: PositivePrice | None = None
    high: PositivePrice | None = None
    low: PositivePrice | None = None
    adjusted_close: PositivePrice | None = None
    dividend: FiniteNumber | None = None
    split_ratio: NonnegativeNumber | None = None

    @field_validator("date")
    @classmethod
    def canonical_date(cls, raw):
        if date.fromisoformat(raw).isoformat() != raw:
            raise ValueError("noncanonical date")
        return raw

    @model_validator(mode="after")
    def consistent_bounds(self):
        observed = [v for v in (self.open, self.close, self.high, self.low) if v is not None]
        if self.high is not None and self.high < max(observed):
            raise ValueError("high is below an observed price")
        if self.low is not None and self.low > min(observed):
            raise ValueError("low is above an observed price")
        return self


def record_history_scope(payload, requested_range, price_basis):
    rows = payload["price_history"]
    payload["metadata"]["price_history_scope"] = {
        "contract_version": HISTORY_CONTRACT_VERSION,
        "requested_range": requested_range,
        "returned_count": len(rows),
        "first_date": rows[0]["date"] if rows else None,
        "last_date": rows[-1]["date"] if rows else None,
        "price_basis": price_basis,
        "calendar_verified": False,
        "adjustment_verified": False,
    }
    if len(rows) < SHORT_HISTORY_OBSERVATIONS:
        payload["metadata"]["data_quality_warnings"].append(
            "price_history_short_observed_window; fewer than 1000 rows, requested coverage unverified"
        )


def history_errors(rows):
    if not rows:
        return ["price_history_empty"]
    errors = []
    if len(rows) < MIN_OBSERVATIONS:
        errors.append("price_history_insufficient_observations")
    previous = None
    for row in rows:
        if not isinstance(row, dict):
            errors.append("price_history_invalid_record")
            continue
        try:
            PriceObservation.model_validate(row)
        except ValidationError as exc:
            for error in exc.errors():
                field = error["loc"][0] if error["loc"] else "ohlc"
                errors.append(f"price_history_invalid_{field}")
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
    return sorted(set(errors))

