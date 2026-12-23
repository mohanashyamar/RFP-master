"""Scoped multi-library retrieval + answer generation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from local_rag.generation.config import generation_from_manifest
from local_rag.generation.pipeline import GenerationPipeline
from local_rag.generation.prompts import build_user_message
from local_rag.generation.runtime import generation_llm_env
from local_rag.generation.status import GENERATION_FAILED_PREFIX, RETRIEVAL_NO_LLM_STATUSES
from local_rag import llm
from local_rag.project.loader import load_manifest
from local_rag.retrieval import RetrievalMetadata, RetrievalOutcome
from local_rag.tool_output_sanitize import sanitize_generation_answer
from local_rag.workspace.loader import load_workspace
from local_rag.workspace.operations import collection_project_ids_for_scope
from local_rag.workspace.scoped_search import (
    ScopedSearchHit,
    ScopedSearchOutcome,
    ScopedSearchSummary,
    execute_scoped_search,
)


@dataclass
class ScopedGeneratePlan:
    scope_node_id: str
    scope_node_type: str
    generator_project_id: str | None
    generator_display_name: str | None
    project_ids: list[str]


@dataclass
class ScopedGenerateContext:
    plan: ScopedGeneratePlan
    search_outcome: ScopedSearchOutcome
    retrieval_outcome: RetrievalOutcome
    ranked_results: list[Any]
    manifest: dict[str, Any] | None


def _display_name_for_project(project_id: str) -> str | None:
    manifest = load_workspace()
    for node in manifest.nodes:
        if node.project_id == project_id:
            return node.display_name
    return project_id


def resolve_generator_project_id(scope_node_id: str, hits: list[ScopedSearchHit]) -> str | None:
    """Collection scope uses its project; grouping scope uses top reranked hit."""
    manifest = load_workspace()
    node = manifest.node_by_id(scope_node_id)
    if node is None:
        return None
    if manifest.is_library_node(node) and node.project_id:
        return node.project_id
    if not hits:
        return None
    top = hits[0]
    top_score = top.result.rerank_score or top.result.vector_score or 0.0
    tied = [
        h for h in hits
        if (h.result.rerank_score or h.result.vector_score or 0.0) == top_score
    ]
    tied.sort(key=lambda h: h.project_id)
    return tied[0].project_id


def _retrieval_outcome_from_hits(
    search_outcome: ScopedSearchOutcome,
    hits: list[ScopedSearchHit],
) -> RetrievalOutcome:
    results = [h.result for h in hits]
    meta = RetrievalMetadata(
        variant_count=0,
        variant_failures=0,
        candidate_count=len(results),
        rerank_count=len(results),
        source_count=len({r.source for r in results}),
        retrieval_ms=0.0,
        rerank_ms=0.0,
        total_ms=0.0,
        top_score=(results[0].rerank_score or results[0].vector_score or 0.0) if results else 0.0,
        used_rescue=False,
    )
    return RetrievalOutcome(
        status=search_outcome.status,
        message=search_outcome.message,
        results=results,
        metadata=meta,
    )


def prepare_scoped_generate(
    *,
    scope_node_id: str,
    query: str,
    max_results: int,
    where: dict[str, Any] | None = None,
    query_variants: list[str] | None = None,
    project_ids: list[str] | None = None,
) -> ScopedGenerateContext:
    manifest = load_workspace()
    node = manifest.node_by_id(scope_node_id)
    if node is None:
        empty = ScopedSearchOutcome(
            status="scope_not_found",
            message=f"Scope node not found: {scope_node_id}",
            hits=[],
            project_ids=[],
            summary=ScopedSearchSummary(0, 0, 0, 0),
        )
        retrieval = _retrieval_outcome_from_hits(empty, [])
        plan = ScopedGeneratePlan(scope_node_id, "", None, None, [])
        return ScopedGenerateContext(plan, empty, retrieval, [], None)

    resolved_project_ids = (
        project_ids if project_ids is not None else collection_project_ids_for_scope(scope_node_id)
    )
    search_outcome = execute_scoped_search(
        resolved_project_ids,
        query=query,
        max_results=max_results,
        where=where,
        scope_node_id=scope_node_id,
        query_variants=query_variants,
    )
    hits = search_outcome.hits
    generator_project_id = resolve_generator_project_id(scope_node_id, hits)
    plan = ScopedGeneratePlan(
        scope_node_id=scope_node_id,
        scope_node_type=node.type,
        generator_project_id=generator_project_id,
        generator_display_name=(
            _display_name_for_project(generator_project_id)
            if generator_project_id
            else None
        ),
        project_ids=project_ids,
    )
    retrieval = _retrieval_outcome_from_hits(search_outcome, hits)
    manifest_dict: dict[str, Any] | None = None
    if generator_project_id and hits:
        loaded = load_manifest(generator_project_id)
        if loaded is not None:
            manifest_dict = loaded.to_dict()
    return ScopedGenerateContext(
        plan=plan,
        search_outcome=search_outcome,
        retrieval_outcome=retrieval,
        ranked_results=retrieval.results,
        manifest=manifest_dict,
    )


async def stream_scoped_answer(
    ctx: ScopedGenerateContext,
    *,
    question: str,
):
    """Async iterator of LLM tokens; empty if generation disabled or no hits."""
    if ctx.search_outcome.status in RETRIEVAL_NO_LLM_STATUSES or not ctx.ranked_results:
        yield "Information not found in knowledge base."
        return
    if ctx.manifest is None:
        yield "Information not found in knowledge base."
        return
    pipeline = GenerationPipeline(ctx.manifest)
    gen_cfg = generation_from_manifest(ctx.manifest)
    if not gen_cfg.enabled:
        yield (
            "[GENERATION NOT CONFIGURED] No LLM provider is set up for this project "
            "(generation.enabled is false in kb.project.yaml). "
            "Use search_org_knowledge instead — Claude reads the retrieved passages "
            "and generates the answer directly as the language model."
        )
        return
    context = pipeline.compile_context(ctx.ranked_results)
    user_message = build_user_message(
        user_template=gen_cfg.user_template,
        question=question,
        context=context,
    )
    try:
        with generation_llm_env(gen_cfg):
            async for token in llm.generate_stream_async(
                question,
                context,
                system=gen_cfg.effective_system_prompt(),
                user_message=user_message,
                max_tokens=gen_cfg.max_output_tokens,
                temperature=gen_cfg.temperature,
            ):
                yield token
    except Exception as exc:
        from local_rag.logger import log

        log.warning("[scoped_generate] Stream LLM call failed: %s", exc)
        yield f"{GENERATION_FAILED_PREFIX} The language model request failed."


def finalize_scoped_answer(
    token_parts: list[str],
    ctx: ScopedGenerateContext | None = None,
) -> str:
    from local_rag.generation.grounding import finalize_generated_answer

    context = ""
    if ctx is not None and ctx.manifest is not None:
        context = GenerationPipeline(ctx.manifest).compile_context(ctx.ranked_results)
    return finalize_generated_answer("".join(token_parts), context) or ""
