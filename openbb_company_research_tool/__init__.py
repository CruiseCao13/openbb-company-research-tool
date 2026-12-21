"""Public offline financial calculation API."""

from research.verification import list_capabilities, request_schema, verify_returns
from research.core.finance import dcf_path, wacc

__version__ = "4.4.0"
__all__ = ["list_capabilities", "verify_returns", "request_schema", "dcf_path", "wacc"]
