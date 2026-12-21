"""Explicit-window validation using exchange_calendars, not a custom schedule."""
from datetime import date, timedelta
from importlib.metadata import version

from history_contract import history_errors


def audit_sessions(rows, start, end, exchange):
    start_day, end_day = date.fromisoformat(start), date.fromisoformat(end)
    if end_day < start_day:
        raise ValueError("end before start")
    errors = history_errors(rows)
    result = {
        "structure_valid": not errors, "structure_errors": errors,
        "calendar_requested": exchange, "window_start": start, "window_end": end,
        "calendar_coverage_verified": False, "expected_count": None,
        "observed_count": len(rows), "missing_sessions": [], "unexpected_sessions": [],
    }
    if errors:
        return result
    try:
        import exchange_calendars as xcals
        # Buffer holiday boundaries; do not guess unsupported calendar aliases.
        cal = xcals.get_calendar(exchange, start=str(start_day - timedelta(days=14)),
                                  end=str(end_day + timedelta(days=14)))
        expected = {str(session.date()) for session in cal.sessions_in_range(start, end)}
        observed = {row["date"] for row in rows}
        result.update(
            calendar_resolved=cal.name, calendar_version=version("exchange-calendars"),
            expected_count=len(expected), missing_sessions=sorted(expected - observed),
            unexpected_sessions=sorted(observed - expected),
            calendar_coverage_verified=bool(expected) and observed == expected,
        )
    except Exception as exc:
        result["calendar_error"] = f"{type(exc).__name__}: {exc}"
    return result

