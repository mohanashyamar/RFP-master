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

from fastapi import APIRouter, HTTPException

from api.errors import raise_from_exception
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from local_rag import config, vectorstore
from local_rag.generation.config import generation_from_manifest
from local_rag.generation.pipeline import GenerationPipeline
from local_rag.generation.prompts import build_user_message
from local_rag.generation.runtime import generation_llm_env
from local_rag import llm
from local_rag.logger import log, log_context
from local_rag.index.chroma_filters import build_chroma_where
from local_rag.retrieval import execute_retrieval_strict
from local_rag.retrieval.errors import EmptyKBError, KBNotReadyError
from local_rag.security.api_key_registry import get_request_api_key_scope
from local_rag.tool_output_sanitize import sanitize_generation_answer
from api.models import ChunkResult

router = APIRouter(prefix="/api", tags=["generate"])


class GenerateRequest(BaseModel):
    question: str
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


def _active_manifest_dict() -> dict:
    manifest = config.get_active_manifest()
    if manifest is not None:
        return manifest.to_dict()
    return {}


def _where_from_request(req: GenerateRequest) -> dict | None:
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
    )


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
    return {
        "variant_count": outcome.metadata.variant_count,
        "variant_failures": outcome.metadata.variant_failures,
        "candidate_count": outcome.metadata.candidate_count,
        "rerank_count": outcome.metadata.rerank_count,
        "source_count": outcome.metadata.source_count,
        "retrieval_ms": outcome.metadata.retrieval_ms,
        "rerank_ms": outcome.metadata.rerank_ms,
        "total_ms": outcome.metadata.total_ms,
        "top_score": outcome.metadata.top_score,
        "used_rescue": outcome.metadata.used_rescue,
        "generation_ms": generation_ms,
    }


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
    if getattr(outcome, "traces", None):
        payload["traces"] = [
            {"name": s.name, "duration_ms": s.duration_ms, "attributes": dict(s.attributes)}
            for s in outcome.traces
        ]
    return payload


@router.post("/generate", responses=merge_responses(RESPONSE_400, RESPONSE_502, RESPONSE_503))
async def generate_answer(req: GenerateRequest):
    _assert_legacy_generate_allowed()
    with log_context(phase="generate"):
        log.info("Generate: q=%d chars", len(req.question))
        t0 = time.perf_counter()
        if not vectorstore.is_ready():
            raise HTTPException(
                status_code=503,
                detail="Knowledge base not ready. Index documents in Libraries → Operate (product UI).",
            )
        pipeline = GenerationPipeline(_active_manifest_dict())
        try:
            result = await pipeline.retrieve_and_generate(
                question=req.question,
                max_results=req.max_results,
                where=_where_from_request(req),
                query_variants=req.query_variants or None,
            )
        except ValueError as exc:
            log.warning("Generate: pipeline validation error: %s", exc)
            raise_from_exception(exc, status_code=400)
        except Exception as exc:
            log.exception("Generate: pipeline failed")
            raise HTTPException(status_code=502, detail=f"LLM error: {exc}") from exc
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
        from local_rag.org.context import get_active_org_id

        emit_usage_event(
            org_id=get_active_org_id(),
            event_type="generate",
            metadata={"route": "legacy"},
        )
        return _results_payload(req, outcome, result.answer, generation_ms=result.generation_ms)


@router.post("/generate/stream", responses=RESPONSE_503)
async def generate_answer_stream(req: GenerateRequest):
    _assert_legacy_generate_allowed()
    log.info("Generate stream: q=%d chars", len(req.question))
    if not vectorstore.is_ready():
        raise HTTPException(
            status_code=503,
            detail="Knowledge base not ready. Index documents in Libraries → Operate (product UI).",
        )
    manifest = _active_manifest_dict()
    pipeline = GenerationPipeline(manifest)
    where = _where_from_request(req)

    async def event_stream():
        try:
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
                    yield f"data: {json.dumps({'type': 'token', 'text': token})}\n\n"
            answer = sanitize_generation_answer("".join(answer_parts))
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
