"""Reranker protocol."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from local_rag.index.types import SearchResult


@runtime_checkable
class Reranker(Protocol):
    """Score and reorder retrieval candidates."""

    def rerank(
        self,
        query: str,
        candidates: list[SearchResult],
        top_n: int,
        *,
        instruction: str = "",
        rerank_query: str | None = None,
    ) -> list[SearchResult]:
        ...

    def is_ready(self) -> bool:
        ...

    def preload(self) -> bool:
        """Optional warm-up; return True when usable."""
        ...
