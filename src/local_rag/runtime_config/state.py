"""In-memory and per-request manifest for manifest-first runtime."""

from __future__ import annotations

import contextvars
import warnings
from contextlib import contextmanager
from typing import Any, Iterator

_active_manifest: Any = None
_request_manifest: contextvars.ContextVar[Any] = contextvars.ContextVar(
    "request_manifest",
    default=None,
)


def get_active_manifest() -> Any:
    return _active_manifest


def set_active_manifest(manifest: Any) -> None:
    """Set process-global manifest (deprecated — prefer ``request_manifest_context``)."""
    warnings.warn(
        "set_active_manifest() is process-global and not safe for concurrent multi-project "
        "requests. Use request_manifest_context() or pass manifest into RAGContext.",
        DeprecationWarning,
        stacklevel=2,
    )
    global _active_manifest
    _active_manifest = manifest


def get_request_manifest() -> Any:
    return _request_manifest.get()


def push_request_manifest(manifest: Any) -> contextvars.Token[Any]:
    return _request_manifest.set(manifest)


def reset_request_manifest(token: contextvars.Token[Any]) -> None:
    _request_manifest.reset(token)


@contextmanager
def request_manifest_context(manifest: Any) -> Iterator[None]:
    token = push_request_manifest(manifest)
    try:
        yield
    finally:
        reset_request_manifest(token)
