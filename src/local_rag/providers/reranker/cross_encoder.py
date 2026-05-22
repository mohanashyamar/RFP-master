"""CrossEncoder reranker provider."""

from __future__ import annotations

from local_rag import config, reranker as reranker_mod
from local_rag.index.types import SearchResult


class CrossEncoderReranker:
    """Wraps module-level CrossEncoder singleton."""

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
        return reranker_mod.rerank(
            query,
            candidates,
            top_n=top_n,
            instruction=inst,
            rerank_query=rerank_query,
        )

    def is_ready(self) -> bool:
        return not reranker_mod._ce_failed and reranker_mod._ce_model is not None  # noqa: SLF001

    def preload(self) -> bool:
        return reranker_mod.preload()
