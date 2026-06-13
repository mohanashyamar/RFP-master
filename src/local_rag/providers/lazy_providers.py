"""Deferred provider construction — avoids boot crashes when models are misconfigured."""

from __future__ import annotations

from typing import Any

from local_rag.contracts.llm import LLMClient
from local_rag.contracts.reranker import Reranker
from local_rag.core.rag_config import RAGConfig
from local_rag.index.types import SearchResult
from local_rag.logger import log


class LazyReranker:
    """Build the real reranker on first use; preload failures do not crash startup."""

    def __init__(
        self,
        manifest: dict[str, Any] | None,
        cfg: RAGConfig,
    ) -> None:
        self._manifest = manifest
        self._cfg = cfg
        self._delegate: Reranker | None = None
        self._build_error: Exception | None = None

    def _get_delegate(self) -> Reranker:
        if self._build_error is not None:
            raise RuntimeError(str(self._build_error)) from self._build_error
        if self._delegate is None:
            try:
                from local_rag.providers.factory import build_reranker

                self._delegate = build_reranker(self._manifest, self._cfg)
            except Exception as exc:
                self._build_error = exc
                raise RuntimeError(str(exc)) from exc
        return self._delegate

    def rerank(
        self,
        query: str,
        candidates: list[SearchResult],
        top_n: int,
        *,
        instruction: str = "",
        rerank_query: str | None = None,
    ) -> list[SearchResult]:
        return self._get_delegate().rerank(
            query,
            candidates,
            top_n,
            instruction=instruction,
            rerank_query=rerank_query,
        )

    def is_ready(self) -> bool:
        if self._delegate is None:
            return False
        return self._delegate.is_ready()

    def preload(self) -> bool:
        try:
            return self._get_delegate().preload()
        except RuntimeError as exc:
            log.warning("[provider] Reranker preload deferred: %s", exc)
            return False


class LazyLLM:
    """Build the LLM client on first completion call."""

    def __init__(self, provider_name: str | None) -> None:
        self._provider_name = provider_name
        self._delegate: LLMClient | None = None

    def _get_delegate(self) -> LLMClient:
        if self._delegate is None:
            from local_rag.providers.llm.factory import build_llm_provider

            self._delegate = build_llm_provider(self._provider_name)
        return self._delegate

    def complete(
        self,
        *,
        system: str,
        user: str,
        max_tokens: int,
    ) -> str:
        return self._get_delegate().complete(system=system, user=user, max_tokens=max_tokens)

    async def complete_async(
        self,
        *,
        system: str,
        user: str,
        max_tokens: int,
    ) -> str:
        return await self._get_delegate().complete_async(
            system=system,
            user=user,
            max_tokens=max_tokens,
        )

    def provider_name(self) -> str:
        return self._get_delegate().provider_name()
