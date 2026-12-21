"""Evidence describing the adapter route and successful dataset sources.

This records observed calls, not independently verified upstream market facts.
"""
from datetime import datetime, timezone
from typing import Any


def record_source(payload: dict[str, Any], dataset: str, provider: str, interface: str, version: str | None = None) -> None:
    payload["metadata"].setdefault("dataset_sources", {})[dataset] = {
        "provider": provider, "interface": interface, "package_version": version
    }


def finalize_provenance(payload: dict[str, Any], requested: str, attempts: list, adapter_attempts: list, fallback_reason: str | None) -> None:
    metadata = payload["metadata"]
    dataset_sources = metadata.pop("dataset_sources", {})
    metadata.pop("adapter_attempts", None)
    metadata.pop("fallback_reason", None)
    retrieved = datetime.now(timezone.utc).isoformat()
    payload["fetched_at"] = retrieved
    metadata["provenance"] = {
        "requested_provider": requested,
        "selected_adapter": payload["provider"],
        "actual_providers": sorted({source["provider"] for source in dataset_sources.values()}),
        "fallback_used": bool(fallback_reason),
        "fallback_reason": fallback_reason,
        "attempts": attempts + adapter_attempts,
        "dataset_sources": dataset_sources,
        "retrieved_at": retrieved,
    }

