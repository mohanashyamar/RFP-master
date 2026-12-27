"""Organization-scoped query endpoints."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator, model_validator

from api.deps.org_request import org_scoped_execution, require_org_path_reader
from api.errors import raise_from_exception
from api.safe_errors import SCOPE_ERROR_DETAIL
from api.openapi_responses import RESPONSE_400, RESPONSE_403, RESPONSE_404, RESPONSE_502, RESPONSE_503, merge_responses

_ORG_QUERY_RESPONSES = merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_404, RESPONSE_502, RESPONSE_503)
_ORG_STREAM_RESPONSES = merge_responses(RESPONSE_400, RESPONSE_403, RESPONSE_404, RESPONSE_503)
from api.services.org_query import (
    OrgQueryFilters,
    build_chroma_where,
    finalize_scoped_answer,
    org_generate_payload,
    prepare_org_generate,
    run_org_generate,
    run_org_search,
    stream_org_generate_tokens,
)
from local_rag.logger import log
from local_rag.org.isolation import OrgIsolationError

router = APIRouter(prefix="/api/organizations", tags=["organizations"])


class OrgQueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=4000)
    question: str | None = Field(
        default=None,
        description="For generate; defaults to query when omitted.",
    )
    generate: bool = Field(
        default=False,
        description="When true, run answer generation instead of search-only.",
    )
    scope_node_id: str | None = Field(default=None, description="Optional structure scope")
    max_results: int = Field(default=5, ge=1, le=20)
    query_variants: list[str] = Field(
        default_factory=list,
        max_length=10,
        description="Optional additional query phrasings for higher recall (max 10).",
    )

    @field_validator("query")
    @classmethod
    def _reject_blank_query(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("query must not be blank")
        return value

    @field_validator("question")
    @classmethod
    def _reject_blank_question(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("question must not be blank")
        return value

    @field_validator("query_variants")
    @classmethod
    def _validate_query_variants(cls, variants: list[str]) -> list[str]:
        if len(variants) > 10:
            raise ValueError("query_variants must contain at most 10 items")
        cleaned: list[str] = []
        for item in variants:
            text = str(item or "").strip()
            if len(text) > 1000:
                raise ValueError("each query_variant must be at most 1000 characters")
            if text:
                cleaned.append(text)
        return cleaned
    agentic: bool = False
    agentic_max_steps: int = Field(default=3, ge=1, le=4)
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


class OrgGenerateRequest(OrgQueryRequest):
    """Backward-compatible body for /generate routes (generate implied)."""

    query: str | None = Field(default=None, max_length=4000)
    generate: bool = True
    question: str = Field(..., min_length=1, max_length=4000)

    @field_validator("query")
    @classmethod
    def _reject_blank_query(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("query must not be blank")
        return value

    @model_validator(mode="after")
    def _default_query_from_question(self) -> OrgGenerateRequest:
        if not self.query or not self.query.strip():
            self.query = self.question
        return self


def _filters_from_request(req: OrgQueryRequest) -> OrgQueryFilters:
    return OrgQueryFilters(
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
        filter_corpus_tags=req.filter_corpus_tags,
    )


def _question_text(req: OrgQueryRequest) -> str:
    if req.question and str(req.question).strip():
        return str(req.question).strip()
    return req.query.strip()


def _record_query_audit(org_id: str, req: OrgQueryRequest, *, action: str) -> None:
    from local_rag.db.audit import audit_log, query_text_hash

    q_hash = query_text_hash(req.query)
    audit_log(
        action=action,
        org_id=org_id,
        resource_type="query",
        resource_id=q_hash,
        metadata={
            "query_hash": q_hash,
            "scope_node_id": req.scope_node_id,
            "max_results": req.max_results,
        },
    )


@router.post("/{org_id}/query", responses=_ORG_QUERY_RESPONSES)
async def query_organization(
    org_id: Annotated[str, Depends(require_org_path_reader)],
    req: OrgQueryRequest,
) -> dict[str, Any]:
    """Primary org query: search by default; set generate=true for a full answer."""
    try:
        with org_scoped_execution(org_id, scope_node_id=req.scope_node_id) as scope:
            where = build_chroma_where(_filters_from_request(req), scope.org_id, scope.project_ids)
            if req.generate:
                payload = await run_org_generate(
                    scope,
                    question=_question_text(req),
                    max_results=req.max_results,
                    where=where,
                    query_variants=req.query_variants or None,
                    agentic=req.agentic,
                    agentic_max_steps=req.agentic_max_steps,
                )
                from api.middleware.usage_metering import schedule_usage_event

                schedule_usage_event(org_id=org_id, event_type="generate", metadata={"max_results": req.max_results})
                _record_query_audit(org_id, req, action="generate")
                return payload
            payload = await asyncio.to_thread(
                run_org_search,
                scope,
                query=req.query.strip(),
                max_results=req.max_results,
                where=where,
                query_variants=req.query_variants or None,
                agentic=req.agentic,
                agentic_max_steps=req.agentic_max_steps,
            )
            from api.middleware.usage_metering import schedule_usage_event

            schedule_usage_event(org_id=org_id, event_type="search", metadata={"max_results": req.max_results})
            _record_query_audit(org_id, req, action="search")
            return payload
    except OrgIsolationError as exc:
        raise_from_exception(exc, status_code=403)


@router.post("/{org_id}/query/stream", responses=_ORG_STREAM_RESPONSES)
async def query_organization_stream(
    org_id: Annotated[str, Depends(require_org_path_reader)],
    req: OrgQueryRequest,
    request: Request,
) -> StreamingResponse:
    """SSE stream for org-scoped answer generation (primary generate surface)."""

    async def event_stream():
        try:
            with org_scoped_execution(org_id, scope_node_id=req.scope_node_id) as scope:
                where = build_chroma_where(_filters_from_request(req), scope.org_id, scope.project_ids)
                question = _question_text(req)
                from api.services.sse_helpers import is_client_disconnected, run_blocking_with_keepalive
                from local_rag.security.stream_pii import StreamingPiiRedactor

                ctx = None
                async for kind, val in run_blocking_with_keepalive(
                    prepare_org_generate,
                    scope,
                    question=question,
                    max_results=req.max_results,
                    where=where,
                    query_variants=req.query_variants or None,
                    agentic=req.agentic,
                    agentic_max_steps=req.agentic_max_steps,
                    request=request,
                ):
                    if kind == "disconnected":
                        return
                    if kind == "keepalive":
                        yield val
                    elif kind == "result":
                        ctx = val
                if ctx is None:
                    return
                from local_rag.generation.status import RETRIEVAL_NO_LLM_STATUSES, no_llm_status_answer

                if ctx.search_outcome.status in RETRIEVAL_NO_LLM_STATUSES:
                    payload = org_generate_payload(
                        question=question,
                        ctx=ctx,
                        answer=no_llm_status_answer(ctx.search_outcome.status, ctx.search_outcome.message),
                        generation_ms=0.0,
                        org_id=scope.org_id,
                        scope_node_id=scope.scope_node_id,
                    )
                    yield f"data: {json.dumps({'type': 'done', **payload})}\n\n"
                    return
                started = time.perf_counter()
                answer_parts: list[str] = []
                redactor = StreamingPiiRedactor()
                completed = False
                try:
                    async for token in stream_org_generate_tokens(
                        ctx, question=question, org_id=scope.org_id, scope_node_id=scope.scope_node_id
                    ):
                        if await is_client_disconnected(request):
                            return
                        answer_parts.append(token)
                        safe_tok = redactor.feed(token)
                        if safe_tok:
                            yield f"data: {json.dumps({'type': 'token', 'text': safe_tok})}\n\n"
                    tail_tok = redactor.flush()
                    if tail_tok:
                        yield f"data: {json.dumps({'type': 'token', 'text': tail_tok})}\n\n"
                    answer = finalize_scoped_answer(answer_parts, ctx)
                    generation_ms = (time.perf_counter() - started) * 1000
                    payload = org_generate_payload(
                        question=question,
                        ctx=ctx,
                        answer=answer,
                        generation_ms=generation_ms,
                        org_id=scope.org_id,
                        scope_node_id=scope.scope_node_id,
                    )
                    yield f"data: {json.dumps({'type': 'done', **payload})}\n\n"
                    completed = True
                finally:
                    from api.middleware.usage_metering import schedule_usage_event

                    schedule_usage_event(
                        org_id=scope.org_id,
                        event_type="generate",
                        metadata={
                            "route": "org_stream",
                            "max_results": req.max_results,
                            **({"disconnected": True} if not completed else {}),
                        },
                    )
                    _record_query_audit(scope.org_id, req, action="generate")
        except OrgIsolationError as exc:
            log.warning("[org_query] Scope error org=%s: %s", org_id, exc)
            yield f"data: {json.dumps({'type': 'error', 'error': SCOPE_ERROR_DETAIL})}\n\n"
        except ValueError as exc:
            log.warning("[org_query] Scope error org=%s: %s", org_id, exc)
            yield f"data: {json.dumps({'type': 'error', 'error': SCOPE_ERROR_DETAIL})}\n\n"
        except HTTPException as exc:
            yield f"data: {json.dumps({'type': 'error', 'error': str(exc.detail)})}\n\n"
        except Exception:
            log.exception("Org query stream error org=%s", org_id)
            yield f"data: {json.dumps({'type': 'error', 'error': 'Generation failed. Check server logs.'})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/{org_id}/search", responses=_ORG_QUERY_RESPONSES)
async def search_organization(
    org_id: Annotated[str, Depends(require_org_path_reader)],
    req: OrgQueryRequest,
) -> dict[str, Any]:
    req.generate = False
    return await query_organization(org_id, req)


@router.post("/{org_id}/generate", responses=_ORG_QUERY_RESPONSES)
async def generate_organization(
    org_id: Annotated[str, Depends(require_org_path_reader)],
    req: OrgGenerateRequest,
) -> dict[str, Any]:
    return await query_organization(org_id, req)


@router.post("/{org_id}/generate/stream", responses=_ORG_STREAM_RESPONSES)
async def generate_organization_stream(
    org_id: Annotated[str, Depends(require_org_path_reader)],
    req: OrgGenerateRequest,
    request: Request,
) -> StreamingResponse:
    req.generate = True
    return await query_organization_stream(org_id, req, request=request)
