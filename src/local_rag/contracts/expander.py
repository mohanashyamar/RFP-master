"""Query expansion protocol."""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class QueryExpander(Protocol):
    """Produce search query variants from a user query."""

    def expand(self, query: str, mode: str) -> list[str]:
        ...
