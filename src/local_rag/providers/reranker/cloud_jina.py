"""Jina cloud reranker provider."""

from __future__ import annotations

from local_rag import config
from local_rag.cloud.rerankers.jina import jina_rerank
from local_rag.index.types import SearchResult


class CloudJinaReranker:
    def rerank(
        self,
        query: str,
        candidates: list[SearchResult],
        top_n: int,
        *,
        instruction: str = "",
        rerank_query: str | None = None,
    ) -> list[SearchResult]:
        inst = instruction or config.RERANK_INSTRUCTION
        scored_query = (rerank_query or query).strip() or query
        return jina_rerank(scored_query, candidates, top_n, inst)

    def is_ready(self) -> bool:
        return bool(getattr(config, "JINA_API_KEY", ""))

    def preload(self) -> bool:
        return self.is_ready()
