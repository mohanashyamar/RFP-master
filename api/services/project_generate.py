"""Project-scoped answer generation (warm registry or cold manifest scope)."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Any

from fastapi import HTTPException

from api.errors import raise_from_exception

from local_rag import llm, vectorstore
from local_rag.generation.config import generation_from_manifest
from local_rag.generation.pipeline import GenerationPipeline
from local_rag.generation.prompts import build_user_message
from local_rag.generation.runtime import generation_llm_env
from local_rag.index.chroma_filters import build_chroma_where
from local_rag.project.loader import load_manifest
from local_rag.project_scope import project_runtime_scope
from local_rag.retrieval import execute_retrieval_strict
from local_rag.retrieval.errors import EmptyKBError, KBNotReadyError
from local_rag.generation.status import (
    GENERATION_FAILED_PREFIX,
    RETRIEVAL_NO_LLM_STATUSES,
    resolve_generation_api_status,
)
from local_rag.tool_output_sanitize import sanitize_generation_answer
from api.models import ChunkResult
from api.routes.generate import GenerateRequest
from api.services.project_runtime import get_registry
from local_rag.workspace.access import AccessDeniedError, assert_project_read_access

_SSE_PREFIX = "data: "


def _where_from_request_for_project(req: GenerateRequest, project_id: str, manifest: object) -> dict | None:
    from local_rag.org.storage import resolve_vector_index_for_project

    index = resolve_vector_index_for_project(
        project_id,
        getattr(manifest, "index", None) if hasattr(manifest, "index") else None,
    )
    uses_org_store = "_workspace/orgs/" in str(index.get("path", ""))
    return build_chroma_where(
        filter_source=req.filter_source,
        filter_doc_type=req.filter_doc_type,
        filter_team=req.filter_team,
        filter_doc_year=req.filter_doc_year,
        filter_corpus_type=req.filter_corpus_type,
        filter_business_unit=req.filter_business_unit,
        filter_sheet_name=req.filter_sheet_name,
        filter_chunk_kind=req.filter_chunk_kind,
        filter_group_label=req.filter_group_label,
        filter_absent_in=req.filter_absent_in,
        filter_period=req.filter_period,
        project_id=project_id if uses_org_store else None,
    )


def _metadata_dict(outcome: object, *, generation_ms: float) -> dict[str, Any]:
    meta = outcome.metadata
    return {
        "variant_count": meta.variant_count,
        "variant_failures": meta.variant_failures,
        "candidate_count": meta.candidate_count,
        "rerank_count": meta.rerank_count,
        "source_count": meta.source_count,
        "retrieval_ms": meta.retrieval_ms,
        "rerank_ms": meta.rerank_ms,
        "total_ms": meta.total_ms,
        "top_score": meta.top_score,
        "used_rescue": meta.used_rescue,
        "generation_ms": generation_ms,
    }


def _no_match_payload(req: GenerateRequest, outcome: object) -> dict[str, Any]:
    ranked = outcome.results
    sources = list({r.source for r in ranked})
    return {
        "question": req.question,
        "answer": "Information not found in knowledge base.",
        "sources": sources,
        "results": [],
        "status": resolve_generation_api_status(outcome.status, "Information not found in knowledge base."),
        "message": outcome.message,
        "metadata": _metadata_dict(outcome, generation_ms=0.0),
    }


def _results_payload(
    req: GenerateRequest,
    outcome: object,
    answer: str | None,
    *,
    generation_ms: float,
) -> dict[str, Any]:
    ranked = outcome.results
    sources = list({r.source for r in ranked})
    results = [ChunkResult.from_search_result(r).model_dump() for r in ranked]
    return {
        "question": req.question,
        "answer": sanitize_generation_answer(answer),
        "sources": sources,
        "results": results,
        "status": resolve_generation_api_status(outcome.status, answer),
        "message": outcome.message,
        "metadata": _metadata_dict(outcome, generation_ms=generation_ms),
    }


def _manifest_dict_for_project(project_id: str) -> tuple[dict[str, Any], object | None, object | None]:
    """Return manifest dict and optional warm (manifest, snapshot, rag_ctx)."""
    manifest = load_manifest(project_id)
    if manifest is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    manifest_dict = manifest.to_dict()
    registry = get_registry()
    if registry.is_running(project_id):
        entry = registry.get_running(project_id)
        return manifest_dict, entry.manifest, entry
    return manifest_dict, manifest, None


async def run_project_generate(project_id: str, req: GenerateRequest) -> dict[str, Any]:
    try:
        assert_project_read_access(project_id)
    except AccessDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    manifest_dict, manifest_obj, warm = _manifest_dict_for_project(project_id)
    scope_manifest = warm.manifest if warm is not None else manifest_obj
    where = _where_from_request_for_project(req, project_id, scope_manifest)

    async def _run() -> dict[str, Any]:
        pipeline = GenerationPipeline(
            manifest_dict,
            ctx=warm.rag_ctx if warm is not None else None,
        )
        try:
            result = await pipeline.retrieve_and_generate(
                question=req.question,
                max_results=req.max_results,
                where=where,
                query_variants=req.query_variants or None,
            )
        except ValueError as exc:
            raise_from_exception(exc, status_code=400)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"LLM error: {exc}") from exc
        outcome = result.outcome
        from local_rag.retrieval.http_audit import audit_retrieval_outcome

        audit_retrieval_outcome(
            tool="project_generate",
            query=req.question,
            outcome=outcome,
            extra={"project_id": project_id},
        )
        if outcome.status in RETRIEVAL_NO_LLM_STATUSES:
            return _no_match_payload(req, outcome)
        if result.answer is None:
            return _results_payload(req, outcome, None, generation_ms=result.generation_ms)
        return _results_payload(req, outcome, result.answer, generation_ms=result.generation_ms)

    if warm is not None:
        with project_runtime_scope(warm.manifest, warm.snapshot):
            if not vectorstore.is_ready():
                raise HTTPException(
                    status_code=503,
                    detail="Knowledge base is not ready. Index documents first.",
                )
            return await _run()
    with project_runtime_scope(manifest_obj):
        from local_rag import config as core_config
        core_config.reload_runtime_config()
        vectorstore.load()
        if not vectorstore.is_ready():
            raise HTTPException(
                status_code=503,
                detail="Knowledge base is not ready. Index documents first.",
            )
        return await _run()


async def project_generate_event_stream(
    project_id: str,
    req: GenerateRequest,
) -> AsyncIterator[str]:
    manifest_dict, manifest_obj, warm = _manifest_dict_for_project(project_id)
    scope_manifest = warm.manifest if warm is not None else manifest_obj
    where = _where_from_request_for_project(req, project_id, scope_manifest)
    scope_snapshot = warm.snapshot if warm is not None else None
    rag_ctx = warm.rag_ctx if warm is not None else None

    with project_runtime_scope(scope_manifest, scope_snapshot):
        if warm is None:
            from local_rag import config as core_config
            core_config.reload_runtime_config()
            vectorstore.load()
        if not vectorstore.is_ready():
            yield (
                _SSE_PREFIX
                + json.dumps(
                    {
                        "type": "error",
                        "detail": "Knowledge base is not ready. Run ingest first.",
                    }
                )
                + "\n\n"
            )
            return
        try:
            try:
                outcome = execute_retrieval_strict(
                    query=req.question,
                    max_results=req.max_results,
                    where=where,
                    query_variants=req.query_variants or None,
                    ctx=rag_ctx,
                )
            except KBNotReadyError:
                yield (
                    _SSE_PREFIX
                    + json.dumps(
                        {
                            "type": "error",
                            "detail": "Knowledge base is not ready. Run ingest first.",
                        }
                    )
                    + "\n\n"
                )
                return
            except EmptyKBError:
                yield (
                    _SSE_PREFIX
                    + json.dumps(
                        {
                            "type": "error",
                            "detail": "Knowledge base is empty. Upload documents first.",
                        }
                    )
                    + "\n\n"
                )
                return
            from local_rag.retrieval.http_audit import audit_retrieval_outcome

            audit_retrieval_outcome(
                tool="project_generate_stream",
                query=req.question,
                outcome=outcome,
                extra={"project_id": project_id},
            )
            if outcome.status in RETRIEVAL_NO_LLM_STATUSES:
                yield f"{_SSE_PREFIX}{json.dumps({'type': 'done', **_no_match_payload(req, outcome)})}\n\n"
                return
            pipeline = GenerationPipeline(manifest_dict, ctx=rag_ctx)
            gen_cfg = generation_from_manifest(manifest_dict)
            if not gen_cfg.enabled:
                payload = _results_payload(req, outcome, None, generation_ms=0.0)
                yield f"{_SSE_PREFIX}{json.dumps({'type': 'done', **payload})}\n\n"
                return
            context = pipeline.compile_context(outcome.results)
            user_message = build_user_message(
                user_template=gen_cfg.user_template,
                question=req.question,
                context=context,
            )
            t0 = time.perf_counter()
            answer_parts: list[str] = []
            with generation_llm_env(gen_cfg):
                async for token in llm.generate_stream_async(
                    req.question,
                    context,
                    system=gen_cfg.effective_system_prompt(),
                    user_message=user_message,
                    max_tokens=gen_cfg.max_output_tokens,
                    temperature=gen_cfg.temperature,
                ):
                    answer_parts.append(token)
                    yield f"{_SSE_PREFIX}{json.dumps({'type': 'token', 'text': token})}\n\n"
            answer = sanitize_generation_answer("".join(answer_parts))
            generation_ms = (time.perf_counter() - t0) * 1000
            payload = _results_payload(req, outcome, answer, generation_ms=generation_ms)
            yield f"{_SSE_PREFIX}{json.dumps({'type': 'done', **payload})}\n\n"
        except Exception as exc:
            from local_rag.logger import log
            log.warning("Project generate stream LLM failed for %s: %s", project_id, exc)
            fail_answer = f"{GENERATION_FAILED_PREFIX} {exc}"
            payload = _results_payload(req, outcome, fail_answer, generation_ms=0.0)
            yield f"{_SSE_PREFIX}{json.dumps({'type': 'done', **payload})}\n\n"
