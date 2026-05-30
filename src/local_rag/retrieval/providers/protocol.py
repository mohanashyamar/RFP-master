"""Retrieval provider protocol for pluggable hybrid search legs."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from local_rag.index.types import SearchResult


@runtime_checkable
class RetrievalProvider(Protocol):
    """Single retrieval backend (dense, sparse, or future ES/Qdrant leg)."""

    @property
    def name(self) -> str:
        """Stable provider id, e.g. chroma-dense or bm25-sparse."""
        ...

    def is_ready(self) -> bool:
        """True when this provider can serve queries."""
        ...

    def reload(self) -> None:
        """Refresh local caches after an external index rebuild."""
        ...

    def search(
        self,
        query: str,
        top_k: int,
        filters: dict | None = None,
    ) -> list[SearchResult]:
        """Return ranked hits for one query variant."""
        ...
