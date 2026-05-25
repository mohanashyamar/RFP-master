"""Typed retrieval errors for API and engine boundaries."""

from __future__ import annotations


class RetrievalError(RuntimeError):
    """Base class for retrieval failures."""


# Re-exported for typed except clauses in API/MCP callers.
__all__ = [
    "RetrievalError",
    "KBNotReadyError",
    "EmptyKBError",
]


class KBNotReadyError(RetrievalError):
    """Vector store is not loaded or not ready for search."""


class EmptyKBError(RetrievalError):
    """Vector store is ready but contains no chunks."""
