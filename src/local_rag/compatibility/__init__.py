"""Model compatibility engine for KB projects."""

from __future__ import annotations

import importlib
from typing import Any

from local_rag.compatibility.types import CompatibilityIssue, IndexFingerprint, UserStatus

__all__ = [
    "CompatibilityIssue",
    "IndexFingerprint",
    "ProbeResult",
    "UserStatus",
    "probe_model",
    "resolve_user_status",
    "validate_project",
]

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "ProbeResult": ("local_rag.compatibility.probe", "ProbeResult"),
    "probe_model": ("local_rag.compatibility.probe", "probe_model"),
    "resolve_user_status": ("local_rag.compatibility.validator", "resolve_user_status"),
    "validate_project": ("local_rag.compatibility.validator", "validate_project"),
}


def __getattr__(name: str) -> Any:
    if name not in _LAZY_EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = _LAZY_EXPORTS[name]
    value = getattr(importlib.import_module(module_name), attr_name)
    globals()[name] = value
    return value


def clear_compatibility_caches() -> None:
    from local_rag.compatibility.catalog import clear_catalog_cache

    clear_catalog_cache()
