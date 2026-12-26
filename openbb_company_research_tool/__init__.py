"""Public offline financial calculation API."""

from research.verification import list_capabilities, request_schema, verify_returns
from research.core.finance import dcf_path, wacc

from research.core.math import log_returns, period_returns
from research.core.business import implied_growth

__version__ = "5.0.0"
__all__ = ["list_capabilities", "verify_returns", "request_schema", "dcf_path", "wacc",
           "implied_growth", "log_returns", "period_returns"]
