"""Pagination helpers for list endpoints.

Most Nexus RAG list routes return the full collection. Audit events accept a
``limit`` (1–1000) and do not expose a cursor; callers page by raising ``limit``
or filtering with ``from`` / ``to``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from typing import Any, TypeVar

T = TypeVar("T")


def iter_items(payload: dict[str, Any], key: str) -> Iterator[Any]:
    items = payload.get(key) or []
    if not isinstance(items, list):
        raise TypeError(f"Expected list at {key!r}")
    yield from items


def collect_items(payload: dict[str, Any], key: str) -> list[Any]:
    return list(iter_items(payload, key))


def page_by_limit(
    fetch: Callable[[int], Sequence[T]],
    *,
    page_size: int = 100,
    max_limit: int = 1000,
) -> list[T]:
    """Fetch a limit-only collection, growing the window until a short page.

    ``GET /api/organizations/{org_id}/audit-events`` is limit-only: the API
    returns the newest ``limit`` rows. This helper starts at ``page_size`` and
    doubles until a page is shorter than the requested limit or ``max_limit``.
    """
    if page_size < 1:
        raise ValueError("page_size must be >= 1")
    limit = min(page_size, max_limit)
    last: list[T] = []
    while True:
        last = list(fetch(limit))
        if len(last) < limit or limit >= max_limit:
            return last
        limit = min(max_limit, limit * 2)
