"""Retrieve context and synthesize an LLM answer."""

from __future__ import annotations

import asyncio

import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

from local_rag import llm
from local_rag.formatting.profiles import get_context_formatter
from local_rag.generation.config import (
    GenerationConfig,
    generation_from_manifest,
    validate_generation_config,
)
from local_rag.generation.status import (
    GENERATION_FAILED_PREFIX,
    RETRIEVAL_NO_LLM_STATUSES,
    no_llm_status_answer,
)
from local_rag.generation.prompts import build_user_message, merge_prompts_from_files
from local_rag.generation.runtime import generation_llm_env
from local_rag.generation.grounding import apply_grounding_check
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
        org_id: str | None = None,
    ) -> None:
        self._ctx = ctx
        raw = manifest or {}
        project_id = str(raw.get("project_id", ""))
        resolved_org = (org_id or "").strip() or None
        if resolved_org is None and project_id:
            try:
                from local_rag.org.storage import require_project_org_id

                resolved_org = require_project_org_id(project_id)
            except Exception:
                resolved_org = None
        self._org_id = resolved_org
        gen_raw = merge_prompts_from_files(project_id, dict(raw.get("generation") or {}))
        merged = {**raw, "generation": gen_raw}
        self._manifest = merged
        from local_rag.prompt.resolve import resolve_prompt_config_uncached

        resolved = resolve_prompt_config_uncached(
            org_id=self._org_id,
            project_id=project_id,
            manifest=merged,
        )
        self._resolved = resolved
        base_cfg = generation_from_manifest(merged)
        self._config = GenerationConfig(
            enabled=base_cfg.enabled,
            credential_ref=base_cfg.credential_ref,
            provider=base_cfg.provider,
            model=base_cfg.model,
            temperature=base_cfg.temperature,
            max_output_tokens=base_cfg.max_output_tokens,
            context_profile=resolved.prompts.context_profile,
            answer_system=resolved.prompts.answer_system,
            user_template=resolved.prompts.user_template,
            mcp_instructions=resolved.prompts.mcp_instructions,
        )
        for msg in validate_generation_config(self._config):
            from local_rag.logger import log
            log.warning("[generation] %s", msg)

    @property
    def config(self) -> GenerationConfig:
        return self._config

    def _trim_for_context(self, ranked: list[Any]) -> list[Any]:
        if not ranked:
            return []
        from local_rag.formatting.token_budget import trim_results_to_token_budget

        formatter = get_context_formatter(self._config.context_profile)
        return trim_results_to_token_budget(ranked, formatter=formatter)

    def compile_context(self, ranked: list[Any]) -> str:
        from local_rag.formatting.xml_delimited import compile_xml_context

        trimmed = self._trim_for_context(ranked)
        return compile_xml_context(
            trimmed,
            profile_id=self._config.context_profile,
            collection_configs=self._resolved.collection_prompts,
        )

    async def _retrieve(
        self,
        *,
        question: str,
        max_results: int,
        where: dict[str, Any] | None,
        query_variants: list[str] | None,
    ) -> RetrievalOutcome:
        from local_rag.core.active_context import get_active_context

        return await asyncio.to_thread(
            execute_retrieval,
            query=question,
            max_results=max_results,
            where=where,
            query_variants=query_variants,
            ctx=self._ctx or get_active_context(),
        )

    async def retrieve_and_generate(
        self,
        *,
        question: str,
        max_results: int = 5,
        where: dict[str, Any] | None = None,
        query_variants: list[str] | None = None,
    ) -> GenerateResult:
        outcome = await self._retrieve(
            question=question,
            max_results=max_results,
            where=where,
            query_variants=query_variants,
        )
        if outcome.status in RETRIEVAL_NO_LLM_STATUSES:
            return GenerateResult(
                question=question,
                answer=no_llm_status_answer(outcome.status, outcome.message),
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
        trimmed_results = self._trim_for_context(outcome.results)
        from local_rag.formatting.xml_delimited import compile_xml_context

        context = compile_xml_context(
            trimmed_results,
            profile_id=self._config.context_profile,
            collection_configs=self._resolved.collection_prompts,
        )
        citations = _citations_from_results(trimmed_results)
        user_message = build_user_message(
            user_template=self._config.user_template,
            question=question,
            context=context,
        )
        t0 = time.perf_counter()
        try:
            with generation_llm_env(self._config, org_id=self._org_id):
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
                answer=f"{GENERATION_FAILED_PREFIX} The language model request failed.",
                outcome=outcome,
                context=context,
                generation_ms=(time.perf_counter() - t0) * 1000,
                citations=citations,
            )
        grounded_answer, _grounded = apply_grounding_check(
            sanitize_generation_answer(answer),
            context,
        )
        return GenerateResult(
            question=question,
            answer=grounded_answer,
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
        query_variants: list[str] | None = None,
    ) -> AsyncIterator[str]:
        """Retrieve context then stream LLM tokens."""
        outcome = await self._retrieve(
            question=question,
            max_results=max_results,
            where=where,
            query_variants=query_variants,
        )
        if outcome.status in RETRIEVAL_NO_LLM_STATUSES:
            yield no_llm_status_answer(outcome.status, outcome.message)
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
            with generation_llm_env(self._config, org_id=self._org_id):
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
            yield f"{GENERATION_FAILED_PREFIX} The language model request failed."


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
