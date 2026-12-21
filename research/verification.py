"""One strict, offline protocol for a user-supplied price history and optional claims."""
from datetime import date
from hashlib import sha256
import json
import math

import pandas as pd

from .core.finance import action_ledger, path_metrics, total_wealth
from .core.math import periodic_rate

SCHEMA = "return-risk/1"
VERSION = "1.0.0"
# Metric -> method, unit, absolute bound, relative bound, relevant extra assumptions.
# Tolerances apply to unrounded decimal inputs, never to percentages printed on a screen.
METRICS = {
    "total_return": ("reinvested_wealth", "decimal_return", 1e-13, 2e-12, ()),
    "annualized_return": ("geometric_periods", "decimal_return", 2e-12, 2e-10, ("periods_per_year",)),
    "volatility": ("sample_std_ddof1", "annualized_decimal", 1e-13, 5e-12, ("periods_per_year",)),
    "max_drawdown": ("running_peak", "decimal_return", 1e-13, 2e-12, ()),
    "sharpe": ("arithmetic_excess", "ratio", 2e-11, 1e-9, ("periods_per_year", "annual_rf")),
    "sortino": ("target_lpm2_all", "ratio", 2e-11, 2e-9, ("periods_per_year", "annual_target")),
    "var": ("empirical_inverse_cdf", "decimal_loss", 1e-13, 2e-12, ("confidence",)),
    "expected_shortfall": ("empirical_fractional_tail", "decimal_loss", 2e-13, 5e-12, ("confidence",)),
}
REQUIRED = {"observations", "basis", "frequency", "periods_per_year",
            "annual_rf", "annual_target", "confidence"}
OPTIONAL = {"expected_sessions", "calendar", "claims", "as_of", "source", "schema"}
FREQUENCIES = ("daily", "weekly", "monthly", "quarterly", "annual", "custom")
FIELDS = {"date", "close", "dividend", "split_ratio"}


def request_schema():
    """JSON Schema for transport. Cross-row and numeric checks run in _inputs."""
    day = {"type": "string", "format": "date", "pattern": r"^\d{4}-\d{2}-\d{2}$"}
    rate = {"type": "number", "exclusiveMinimum": -1}
    positive = {"type": "number", "exclusiveMinimum": 0}
    row = dict(type="object", required=sorted(FIELDS), additionalProperties=False,
               properties=dict(date=day, close=positive, split_ratio=positive,
                               dividend={"type": "number", "minimum": 0}))
    claim = dict(type="object", additionalProperties=False,
                 required=["value", "method", "unit", "formula_version", "parameters"],
                 properties=dict(value={"type": "number"}, unit={"type": "string"},
                                 method={"type": "string"}, formula_version={"type": "string"},
                                 parameters=dict(type="object", additionalProperties={"type": ["number", "string"]}),
                                 input_digest={"type": "string"}))
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": SCHEMA, "type": "object", "additionalProperties": False,
        "required": sorted(REQUIRED),
        "oneOf": [{"required": ["calendar"]}, {"required": ["expected_sessions"]}],
        "properties": dict(schema={"const": SCHEMA}, source={"type": "string", "minLength": 1},
                           as_of=day, calendar={"const": "XNYS"},
                           expected_sessions=dict(type="array", items=day, minItems=2, uniqueItems=True),
                           observations=dict(type="array", items=row, minItems=2),
                           basis={"enum": ["raw", "split_adjusted"]}, frequency={"enum": list(FREQUENCIES)},
                           annual_rf=rate, annual_target=rate,
                           periods_per_year=dict(type="integer", minimum=1, maximum=1000000),
                           confidence=dict(type="number", exclusiveMinimum=0, exclusiveMaximum=1),
                           claims=dict(type="object", additionalProperties=claim))
    }


def list_capabilities():
    return dict(schema=SCHEMA, formula_version=VERSION, offline=True,
                metrics={name: dict(method=m, unit=u, absolute_tolerance=a,
                                    relative_tolerance=r, parameters=["basis", "frequency", *params])
                         for name, (m, u, a, r, params) in METRICS.items()})


class Invalid(ValueError):
    def __init__(self, reason, *, missing=False):
        super().__init__(reason)
        self.missing = missing


def _number(x):
    try:
        return type(x) in (int, float) and math.isfinite(x)
    except OverflowError:
        return False


def _date(value):
    if not isinstance(value, str) or len(value) != 10:
        raise Invalid("expected YYYY-MM-DD")
    d = date.fromisoformat(value)
    if d.isoformat() != value:
        raise Invalid("expected YYYY-MM-DD")
    return value


def _sessions(req, days):
    if ("expected_sessions" in req) == ("calendar" in req):
        raise Invalid("supply exactly one of expected_sessions or calendar")
    if "calendar" in req:
        if req["calendar"] != "XNYS" or req["frequency"] != "daily":
            raise Invalid("only daily XNYS is supported for automatic calendar checks")
        try:
            import exchange_calendars as xc
        except ImportError:
            raise Invalid("install the calendars extra or supply expected_sessions", missing=True) from None
        cal = xc.get_calendar("XNYS", start=days[0], end=days[-1])
        schedule = [str(day.date()) for day in cal.sessions_in_range(days[0], days[-1])]
    else:
        if not isinstance(req["expected_sessions"], list):
            raise Invalid("expected_sessions must be a list")
        schedule = [_date(x) for x in req["expected_sessions"]]
    if schedule != sorted(set(schedule)) or not schedule:
        raise Invalid("expected_sessions must be nonempty, ordered and unique")
    if days != schedule:
        missing = sorted(set(schedule) - set(days))
        extra = sorted(set(days) - set(schedule))
        raise Invalid(f"session mismatch, missing={missing[:5]}, extra={extra[:5]}",
                      missing=bool(missing and not extra))
    return schedule


def _inputs(req):
    if not isinstance(req, dict) or not all(isinstance(k, str) for k in req):
        raise Invalid("expected a JSON object")
    if req.get("schema", SCHEMA) != SCHEMA:
        raise Invalid("unsupported request schema")
    if set(req) - REQUIRED - OPTIONAL:
        raise Invalid("unknown request field")
    if REQUIRED - set(req):
        raise Invalid("missing " + ", ".join(sorted(REQUIRED - set(req))), missing=True)
    if req["basis"] not in ("raw", "split_adjusted"):
        raise Invalid("use raw or split_adjusted prices excluding reinvested dividends")
    if req["frequency"] not in FREQUENCIES:
        raise Invalid("invalid observation frequency")
    periods = req["periods_per_year"]
    if type(periods) is not int or not 1 <= periods <= 1000000:
        raise Invalid("periods_per_year must be a positive supported integer")
    fixed = {"monthly": 12, "quarterly": 4, "annual": 1}
    if fixed.get(req["frequency"], periods) != periods:
        raise Invalid("frequency conflicts with annualization")
    if not _number(req["confidence"]) or not 0 < req["confidence"] < 1:
        raise Invalid("confidence must lie strictly between zero and one")
    for field in ("annual_rf", "annual_target"):
        periodic_rate(req[field], periods)
    if "source" in req and (not isinstance(req["source"], str) or not req["source"].strip()):
        raise Invalid("source must be a nonempty label")
    if not isinstance(req.get("claims", {}), dict) or not all(isinstance(k, str) for k in req.get("claims", {})):
        raise Invalid("claims must be keyed by metric")
    rows = req["observations"]
    if not isinstance(rows, list):
        raise Invalid("observations must be a list")
    if len(rows) < 2:
        raise Invalid("at least two observations required", missing=True)
    days = []
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) - FIELDS:
            raise Invalid(f"invalid fields at row {i}")
        if FIELDS - set(row) or any(v is None for v in row.values()):
            raise Invalid(f"missing field at row {i}", missing=True)
        days.append(_date(row["date"]))
        if not all(_number(row[k]) for k in ("close", "dividend", "split_ratio")):
            raise Invalid(f"non-numeric price or action at row {i}")
        if row["close"] <= 0 or row["dividend"] < 0 or row["split_ratio"] <= 0:
            raise Invalid(f"invalid price or action at row {i}")
        if req["basis"] == "split_adjusted" and row["split_ratio"] != 1:
            raise Invalid(f"split already included in adjusted basis at row {i}")
        if i == 0 and (row["dividend"] != 0 or row["split_ratio"] != 1):
            raise Invalid("first close establishes ownership, remove opening actions or supply prior close")
    if days != sorted(set(days)):
        raise Invalid("dates must be strictly increasing and unique")
    if "as_of" in req and _date(req["as_of"]) < days[-1]:
        raise Invalid("observation after as_of")
    schedule = _sessions(req, days)
    return pd.DataFrame(rows).set_index("date"), pd.Index(schedule)


def _compare(result, claim, digest):
    if not isinstance(claim, dict) or not _number(claim.get("value")):
        return dict(status="INVALID_INPUT", reason="finite numeric claim required")
    keys = ("unit", "method", "formula_version", "parameters")
    if set(claim) - {"value", "input_digest", *keys}:
        return dict(status="INVALID_INPUT", reason="unknown claim field")
    if any(k not in claim for k in keys):
        return dict(status="INSUFFICIENT_DATA", reason="missing comparison definition")
    if not isinstance(claim["parameters"], dict) or any(
        not isinstance(claim[k], str) for k in keys[:-1]
    ):
        return dict(status="INVALID_INPUT", reason="malformed comparison definition")
    mismatches = [k for k in keys if claim[k] != result[k]]
    if "input_digest" in claim and claim["input_digest"] != digest:
        mismatches.append("input_digest")
    if ("input_digest" in claim and not isinstance(claim["input_digest"], str)) or any(
        not isinstance(k, str) or not (isinstance(v, str) or _number(v))
        for k, v in claim["parameters"].items()
    ):
        return dict(status="INVALID_INPUT", reason="invalid digest or non-scalar parameter")
    if mismatches:
        return dict(status="DEFINITION_MISMATCH", fields=mismatches,
                    submitted=claim, difference=None)
    if result["status"] != "SUCCESS":
        return dict(status=result["status"], reason=result["reason"])
    _, _, absolute, relative, _ = METRICS[result["metric"]]
    difference = result["value"] - claim["value"]
    if not math.isfinite(difference):
        return dict(status="INVALID_INPUT", reason="difference outside floating-point range")
    match = math.isclose(result["value"], claim["value"], abs_tol=absolute, rel_tol=relative)
    return dict(status="MATCH" if match else "MISMATCH", submitted=claim["value"],
                difference=difference, absolute_tolerance=absolute, relative_tolerance=relative,
                reason="within_tolerance" if match else "outside_tolerance")


def _digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"),
                             allow_nan=False, ensure_ascii=True).encode("ascii")).hexdigest()


def verify_returns(request):
    """Calculate all supported metrics and compare claims under matching definitions."""
    try:
        frame, sessions = _inputs(request)
        digest = _digest({k: v for k, v in request.items() if k not in {"claims", "schema"}})
        wealth = total_wealth(frame, basis=request["basis"])
        arguments = {k: request[k] for k in ("annual_rf", "annual_target", "periods_per_year", "confidence")}
        values, errors = path_metrics(wealth, sessions, **arguments)
        metrics, comparisons = {}, {}
        for key, (method, unit, _, _, parameters) in METRICS.items():
            reason = errors.get(key)
            status = ("INSUFFICIENT_DATA" if reason == "requires_two_returns" else
                      "UNDEFINED" if reason else "SUCCESS")
            metrics[key] = dict(metric=key, status=status, value=values[key], reason=reason,
                                method=method, unit=unit, formula_version=VERSION,
                                parameters={k: request[k] for k in ("basis", "frequency", *parameters)})
        for key, claim in request.get("claims", {}).items():
            comparisons[key] = (_compare(metrics[key], claim, digest) if key in metrics
                                else dict(status="UNSUPPORTED", reason="unknown metric"))
        return dict(schema=SCHEMA, status="PARTIAL" if errors else "SUCCESS", data_quality="LIMITED",
                    as_of=request.get("as_of", sessions[-1]), input_digest=digest,
                    inputs=dict(first=sessions[0], last=sessions[-1], observations=len(frame),
                                sessions_sha256=_digest(sessions.tolist())),
                    assumptions=dict(**arguments, basis=request["basis"], frequency=request["frequency"],
                                     dividend_reinvestment="ex_date_close_post_split_shares",
                                     calendar=request.get("calendar", "caller_schedule")),
                    sources=[request["source"]] if "source" in request else [],
                    diagnostics=dict(intervals=len(frame)-1, undefined=errors, schedule_match=True,
                                     actions=action_ledger(frame, wealth, basis=request["basis"])),
                    metrics=metrics, comparisons=comparisons,
                    warnings=["external_data_not_authenticated"],
                    limitations=["caller_action_completeness", "historical_calculation_only",
                                 "claim_input_identity_unchecked_without_digest"])
    except Invalid as exc:
        status = "INSUFFICIENT_DATA" if exc.missing else "INVALID_INPUT"
        return dict(schema=SCHEMA, status=status, data_quality="MISSING" if exc.missing else "INVALID",
                    diagnostics=dict(reason=str(exc)))
    except (ValueError, TypeError, ArithmeticError, IndexError):
        return dict(schema=SCHEMA, status="INVALID_INPUT", data_quality="INVALID",
                    diagnostics=dict(reason="invalid date, rate or numeric range"))
