"""
api/routes/generate.py
-----------------------
POST /api/generate — hybrid search with optional LLM answer synthesis.
LLM is skipped when retrieval status is empty_kb / no_match / retrieval_error,
or when the pipeline returns no answer (retrieval-only mode).
"""

from __future__ import annotations
from api.openapi_responses import (
    merge_responses,
    RESPONSE_400,
    RESPONSE_403,
    RESPONSE_404,
    RESPONSE_409,
    RESPONSE_413,
    RESPONSE_415,
    RESPONSE_422,
    RESPONSE_500,
    RESPONSE_502,
    RESPONSE_503,
)


import json
import time
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from api.deps.org_request import legacy_org_from_header, org_scoped_execution
from api.errors import raise_from_exception
from api.safe_errors import LLM_UNAVAILABLE_DETAIL
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from local_rag import config, vectorstore
from local_rag.generation.config import generation_from_manifest
from local_rag.generation.pipeline import GenerationPipeline
from local_rag.generation.prompts import build_user_message
from local_rag.generation.runtime import generation_llm_env
from local_rag import llm
from local_rag.logger import log, log_context
from api.services.retrieval_metadata import retrieval_metadata_payload
from local_rag.retrieval import execute_retrieval_strict
from local_rag.retrieval.errors import EmptyKBError, KBNotReadyError
from local_rag.security.api_key_registry import get_request_api_key_scope
from local_rag.tool_output_sanitize import sanitize_generation_answer
from api.models import ChunkResult

router = APIRouter(prefix="/api", tags=["generate"])


class GenerateRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    max_results: int = Field(default=5, ge=1, le=20)
    query_variants: list[str] = Field(default_factory=list)
    filter_source: str | None = None
    filter_doc_type: str | None = None
    filter_team: str | None = None
    filter_doc_year: str | None = None
    filter_corpus_type: str | None = None
    filter_business_unit: str | None = None
    filter_sheet_name: str | None = None
    filter_chunk_kind: str | None = None
    filter_group_label: str | None = None
    filter_absent_in: str | None = None
    filter_period: str | None = None
    filter_corpus_tags: dict[str, str] | None = None


def _active_manifest_dict() -> dict:
    manifest = config.get_active_manifest()
    if manifest is not None:
        return manifest.to_dict()
    return {}


def _where_from_request(
    req: GenerateRequest,
    *,
    org_id: str,
    project_ids: list[str],
) -> dict | None:
    from api.services.index_filter_bridge import index_filter_from_request

    return index_filter_from_request(req, org_id=org_id, project_scope=project_ids)


def _assert_legacy_generate_allowed() -> None:
    scope = get_request_api_key_scope()
    if scope is None or "*" in scope:
        return
    raise HTTPException(
        status_code=403,
        detail=(
            "Legacy /api/generate endpoints are disabled for org-scoped API keys. "
            "Use /api/projects/{project_id}/generate or /api/organizations/{org_id}/query."
        ),
    )


def _no_match_payload(req: GenerateRequest, outcome) -> dict:
    ranked = outcome.results
    sources = list({r.source for r in ranked})
    return {
        "question": req.question,
        "answer": "Information not found in knowledge base.",
        "sources": sources,
        "results": [],
        "status": outcome.status,
        "message": outcome.message,
        "metadata": _metadata_dict(outcome, generation_ms=0.0),
    }


def _metadata_dict(outcome, *, generation_ms: float) -> dict:
    meta = outcome.metadata
    payload = retrieval_metadata_payload(meta)
    payload.update(
        {
            "variant_count": meta.variant_count,
            "variant_failures": meta.variant_failures,
            "candidate_count": meta.candidate_count,
            "rerank_count": meta.rerank_count,
            "source_count": meta.source_count,
            "retrieval_ms": meta.retrieval_ms,
            "rerank_ms": meta.rerank_ms,
            "total_ms": meta.total_ms,
            "top_score": meta.top_score,
            "generation_ms": generation_ms,
            "answer_chars": 0,
        }
    )
    return payload


def _results_payload(
    req: GenerateRequest,
    outcome,
    answer: str | None,
    *,
    generation_ms: float,
) -> dict:
    ranked = outcome.results
    sources = list({r.source for r in ranked})
    results = [ChunkResult.from_search_result(r).model_dump() for r in ranked]
    payload = {
        "question": req.question,
        "answer": sanitize_generation_answer(answer),
        "sources": sources,
        "results": results,
        "status": outcome.status,
        "message": outcome.message,
        "metadata": _metadata_dict(outcome, generation_ms=generation_ms),
    }
    traces: list[dict[str, Any]] = []
    if getattr(outcome, "traces", None):
        traces = [
            {"name": s.name, "duration_ms": s.duration_ms, "attributes": dict(s.attributes)}
            for s in outcome.traces
        ]
    if answer is not None and generation_ms > 0:
        traces.append(
            {
                "name": "generation",
                "duration_ms": round(generation_ms, 2),
                "attributes": {"chars": len(answer)},
            },
        )
    if traces:
        payload["traces"] = traces
    return payload


@router.post("/generate", responses=merge_responses(RESPONSE_400, RESPONSE_502, RESPONSE_503))
async def generate_answer(
    req: GenerateRequest,
    org_id: Annotated[str, Depends(legacy_org_from_header)],
):
    _assert_legacy_generate_allowed()
    with org_scoped_execution(org_id) as scope:
        with log_context(phase="generate"):
            log.info("Generate: q=%d chars org=%s", len(req.question), org_id)
            t0 = time.perf_counter()
            if not vectorstore.is_ready():
                raise HTTPException(
                    status_code=503,
                    detail="Knowledge base not ready. Index documents in Libraries → Operate (product UI).",
                )
            where = _where_from_request(req, org_id=org_id, project_ids=scope.project_ids)
            pipeline = GenerationPipeline(_active_manifest_dict(), org_id=org_id)
            try:
                result = await pipeline.retrieve_and_generate(
                    question=req.question,
                    max_results=req.max_results,
                    where=where,
                    query_variants=req.query_variants or None,
                )
            except ValueError as exc:
                log.warning("Generate: pipeline validation error: %s", exc)
                raise_from_exception(exc, status_code=400)
            except Exception as exc:
                log.warning("Generate: pipeline failed org=%s: %s", org_id, exc)
                raise HTTPException(status_code=502, detail=LLM_UNAVAILABLE_DETAIL) from exc
            outcome = result.outcome
            ranked = outcome.results
            if outcome.status in {"empty_kb", "no_match", "retrieval_error"}:
                return _no_match_payload(req, outcome)
            if result.answer is None:
                log.info("Generate: retrieval-only, %d chunk(s)", len(ranked))
                return _results_payload(req, outcome, None, generation_ms=result.generation_ms)
            log.info(
                "Generate: answer=%d chars, sources=%d (%.2fs)",
                len(result.answer),
                len({r.source for r in ranked}),
                time.perf_counter() - t0,
            )
            from api.middleware.usage_metering import emit_usage_event

            emit_usage_event(
                org_id=org_id,
                event_type="generate",
                metadata={"route": "legacy"},
            )
            return _results_payload(req, outcome, result.answer, generation_ms=result.generation_ms)


@router.post("/generate/stream", responses=RESPONSE_503)
async def generate_answer_stream(
    req: GenerateRequest,
    org_id: Annotated[str, Depends(legacy_org_from_header)],
):
    _assert_legacy_generate_allowed()
    log.info("Generate stream: q=%d chars org=%s", len(req.question), org_id)
    if not vectorstore.is_ready():
        raise HTTPException(
            status_code=503,
            detail="Knowledge base not ready. Index documents in Libraries → Operate (product UI).",
        )
    manifest = _active_manifest_dict()

    async def event_stream():
        try:
            with org_scoped_execution(org_id) as scope:
                pipeline = GenerationPipeline(manifest, org_id=org_id)
                where = _where_from_request(req, org_id=org_id, project_ids=scope.project_ids)
                try:
                    outcome = execute_retrieval_strict(
                        query=req.question,
                        max_results=req.max_results,
                        where=where,
                        query_variants=req.query_variants or None,
                    )
                except KBNotReadyError:
                    yield (
                        "data: "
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
                        "data: "
                        + json.dumps(
                            {
                                "type": "error",
                                "detail": "Knowledge base is empty. Upload documents first.",
                            }
                        )
                        + "\n\n"
                    )
                    return
                if outcome.status in {"empty_kb", "no_match", "retrieval_error"}:
                    yield f"data: {json.dumps({'type': 'done', **_no_match_payload(req, outcome)})}\n\n"
                    return
                gen_cfg = generation_from_manifest(manifest)
                if not gen_cfg.enabled:
                    payload = _results_payload(req, outcome, None, generation_ms=0.0)
                    yield f"data: {json.dumps({'type': 'done', **payload})}\n\n"
                    return
                context = pipeline.compile_context(outcome.results)
                user_message = build_user_message(
                    user_template=gen_cfg.user_template,
                    question=req.question,
                    context=context,
                )
                t0 = time.perf_counter()
                answer_parts: list[str] = []
                with generation_llm_env(gen_cfg, org_id=org_id):
                    async for token in llm.generate_stream_async(
                        req.question,
                        context,
                        system=gen_cfg.effective_system_prompt(),
                        user_message=user_message,
                        max_tokens=gen_cfg.max_output_tokens,
                        temperature=gen_cfg.temperature,
                    ):
                        answer_parts.append(token)
                        yield f"data: {json.dumps({'type': 'token', 'text': token})}\n\n"
                from local_rag.generation.grounding import finalize_generated_answer

                answer = finalize_generated_answer("".join(answer_parts), context)
                generation_ms = (time.perf_counter() - t0) * 1000
                payload = _results_payload(req, outcome, answer, generation_ms=generation_ms)
                yield f"data: {json.dumps({'type': 'done', **payload})}\n\n"
        except Exception:
            log.exception("Generate stream failed")
            yield f"data: {json.dumps({'type': 'error', 'error': 'Generation failed. Check server logs.'})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
