"""Public entry for an offline, conditional decision record."""
import json
from pathlib import Path

import numpy as np
from pydantic import ValidationError

from .context import assemble
from .review import Case, POLICY, compare

__all__ = ["Case", "review"]


def _plain(value):
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError("unserializable evidence")


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate input key")
    return dict(pairs)


def review(bundle: Path, data: Path, snapshot: Path | None = None):
    """No valuation rebuild. Missing or inconsistent input cannot unlock a decision."""
    try:
        raw = json.loads((bundle / "case.json").read_text(), object_pairs_hook=_unique)
        case = Case.model_validate(raw)
        evidence = assemble(case, bundle, data, snapshot)
        # Convert NumPy scalars before the canonical hash. Reject undefined metrics.
        evidence = json.loads(json.dumps(evidence, allow_nan=False, default=_plain))
        result = compare(case, evidence)
        return json.loads(json.dumps(result, allow_nan=False, default=_plain))
    except (OSError, ValueError, KeyError, ArithmeticError, ImportError, TypeError, IndexError) as exc:
        reasons = [f"unavailable_or_invalid:{type(exc).__name__}"]
        if isinstance(exc, ValidationError):
            reasons.extend("invalid:" + ".".join(map(str, x["loc"]))
                           for x in exc.errors(include_input=False))
        return dict(policy=POLICY, status="BLOCKED", action="NO_ACTION", execution_allowed=False,
                    blockers=reasons, alternatives={})
