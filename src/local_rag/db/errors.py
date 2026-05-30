"""Database store errors."""

from __future__ import annotations


class ConcurrentUpdateError(RuntimeError):
    """Optimistic lock failure on manifest save."""
