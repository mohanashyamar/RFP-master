"""Retrieve context and synthesize an LLM answer."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

from local_rag import llm
from local_rag.formatting.profiles import get_context_formatter
from local_rag.formatting.xml_delimited import default_max_context_chars
from local_rag.generation.config import (
    GenerationConfig,
    generation_from_manifest,
    validate_generation_config,
)
from local_rag.generation.status import GENERATION_FAILED_PREFIX, RETRIEVAL_NO_LLM_STATUSES
from local_rag.generation.prompts import build_user_message, merge_prompts_from_files
from local_rag.generation.runtime import generation_llm_env
from local_rag.tool_output_sanitize import sanitize_generation_answer
from local_rag.core.context import RAGContext
from local_rag.retrieval import execute_retrieval, RetrievalOutcome


@dataclass
class GenerateResult:
    question: str
    answer: str | None
    outcome: RetrievalOutcome
    context: str
    generation_ms: float
    citations: list[str] = field(default_factory=list)


def _citations_from_results(ranked: list[Any]) -> list[str]:
    seen: set[str] = set()
    citations: list[str] = []
    for item in ranked:
        source = getattr(item, "source", None)
        if not source or not isinstance(source, str):
            continue
        if source in seen:
            continue
        seen.add(source)
        citations.append(source)
    return citations


class GenerationPipeline:
    def __init__(
        self,
        manifest: dict[str, Any] | None = None,
        *,
        ctx: RAGContext | None = None,
    ) -> None:
        self._ctx = ctx
        raw = manifest or {}
        project_id = str(raw.get("project_id", ""))
        gen_raw = merge_prompts_from_files(project_id, dict(raw.get("generation") or {}))
        merged = {**raw, "generation": gen_raw}
        self._manifest = merged
        self._config = generation_from_manifest(merged)
        for msg in validate_generation_config(self._config):
            from local_rag.logger import log
            log.warning("[generation] %s", msg)

    @property
    def config(self) -> GenerationConfig:
        return self._config

    def compile_context(self, ranked: list[Any]) -> str:
        formatter = get_context_formatter(self._config.context_profile)
        budget = default_max_context_chars()
        if not ranked or budget <= 0:
            return formatter.format(ranked)
        ordered = sorted(
            ranked,
            key=lambda r: getattr(r, "rerank_score", 0) or 0,
            reverse=True,
        )
        trimmed: list[Any] = []
        for res in ordered:
            trial = trimmed + [res]
            if len(formatter.format(trial)) > budget and trimmed:
                break
            trimmed = trial
        if not trimmed and ordered:
            trimmed = [ordered[0]]
        return formatter.format(trimmed)

    async def retrieve_and_generate(
        self,
        *,
        question: str,
        max_results: int = 5,
        where: dict[str, Any] | None = None,
    ) -> GenerateResult:
        from local_rag.core.active_context import get_active_context
        outcome = execute_retrieval(
            query=question,
            max_results=max_results,
            where=where,
            ctx=self._ctx or get_active_context(),
        )
        if outcome.status in RETRIEVAL_NO_LLM_STATUSES:
            return GenerateResult(
                question=question,
                answer="Information not found in knowledge base.",
                outcome=outcome,
                context="",
                generation_ms=0.0,
                citations=[],
            )
        if not self._config.enabled:
            return GenerateResult(
                question=question,
                answer=None,
                outcome=outcome,
                context="",
                generation_ms=0.0,
                citations=[],
            )
        context = self.compile_context(outcome.results)
        citations = _citations_from_results(outcome.results)
        user_message = build_user_message(
            user_template=self._config.user_template,
            question=question,
            context=context,
        )
        t0 = time.perf_counter()
        try:
            with generation_llm_env(self._config):
                answer = await llm.generate_async(
                    question,
                    context,
                    system=self._config.effective_system_prompt(),
                    user_message=user_message,
                    max_tokens=self._config.max_output_tokens,
                    temperature=self._config.temperature,
                )
        except Exception as exc:
            from local_rag.logger import log

            log.warning("[generation] LLM call failed: %s", exc)
            return GenerateResult(
                question=question,
                answer=f"{GENERATION_FAILED_PREFIX} {exc}",
                outcome=outcome,
                context=context,
                generation_ms=(time.perf_counter() - t0) * 1000,
                citations=citations,
            )
        return GenerateResult(
            question=question,
            answer=sanitize_generation_answer(answer),
            outcome=outcome,
            context=context,
            generation_ms=(time.perf_counter() - t0) * 1000,
            citations=citations,
        )

    async def stream_generate(
        self,
        *,
        question: str,
        max_results: int = 5,
        where: dict[str, Any] | None = None,
    ) -> AsyncIterator[str]:
        """Retrieve context then stream LLM tokens."""
        from local_rag.core.active_context import get_active_context
        outcome = execute_retrieval(
            query=question,
            max_results=max_results,
            where=where,
            ctx=self._ctx or get_active_context(),
        )
        if outcome.status in RETRIEVAL_NO_LLM_STATUSES:
            yield "Information not found in knowledge base."
            return
        if not self._config.enabled:
            return
        context = self.compile_context(outcome.results)
        user_message = build_user_message(
            user_template=self._config.user_template,
            question=question,
            context=context,
        )
        try:
            with generation_llm_env(self._config):
                async for token in llm.generate_stream_async(
                    question,
                    context,
                    system=self._config.effective_system_prompt(),
                    user_message=user_message,
                    max_tokens=self._config.max_output_tokens,
                    temperature=self._config.temperature,
                ):
                    yield token
        except Exception as exc:
            from local_rag.logger import log

            log.warning("[generation] Stream LLM call failed: %s", exc)
            yield f"{GENERATION_FAILED_PREFIX} {exc}"


async def retrieve_and_generate(
    question: str,
    manifest: dict[str, Any] | None,
    *,
    max_results: int = 5,
    where: dict[str, Any] | None = None,
) -> GenerateResult:
    from local_rag.generation.cache import get_cached_generation_pipeline
    pipeline = get_cached_generation_pipeline(manifest)
    return await pipeline.retrieve_and_generate(
        question=question,
        max_results=max_results,
        where=where,
    )
