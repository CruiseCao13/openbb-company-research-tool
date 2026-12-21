"""Compatibility import for the existing CLI and chart provider."""

# Legacy scripts can be invoked directly from outside the repository.
import sys
from pathlib import Path

root = str(Path(__file__).resolve().parents[1])
if root not in sys.path:
    sys.path.insert(0, root)

from research.core.math import (
    DRAWDOWN_FORMULA_VERSION,
    drawdown_path,
    max_drawdown,
    rolling_return,
    sortino_ratio,
)

__all__ = [
    "DRAWDOWN_FORMULA_VERSION", "drawdown_path", "max_drawdown",
    "rolling_return", "sortino_ratio",
]
