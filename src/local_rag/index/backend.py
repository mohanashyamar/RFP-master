"""Index backend protocol — Chroma + BM25 MVP implementation."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from local_rag.index.types import KBStatus, SearchResult


@runtime_checkable
class IndexBackend(Protocol):
    """Abstraction for vector + sparse index stores."""

    def load(self) -> bool:
        ...

    def is_ready(self) -> bool:
        ...

    def status(self) -> KBStatus:
        ...

    def hybrid_search(
        self,
        query: str,
        *,
        top_n: int = 10,
        where: dict | None = None,
    ) -> list[SearchResult]:
        ...


class ChromaBm25Backend:
    """MVP backend delegating to existing vectorstore module."""

    def load(self) -> bool:
        from local_rag.vectorstore.cache import get_db
        return get_db().load()

    def is_ready(self) -> bool:
        from local_rag.vectorstore.cache import get_db
        return get_db().is_ready()

    def status(self) -> KBStatus:
        from local_rag.vectorstore.cache import get_db
        return get_db().status()

    def hybrid_search(
        self,
        query: str,
        *,
        top_n: int = 10,
        where: dict | None = None,
    ) -> list[SearchResult]:
        from local_rag import vectorstore
        return vectorstore.hybrid_search(query, top_n=top_n, where=where)
