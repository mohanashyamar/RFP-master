"""
api/routes/generate.py
-----------------------
POST /api/generate — org-scoped hybrid search with optional LLM answer synthesis.

Prefer POST /api/organizations/{org_id}/generate for new integrations.
"""

from __future__ import annotations

import json
import time
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from api.deps.org_request import legacy_org_from_header, org_scoped_execution
from api.errors import raise_from_exception
from api.openapi_responses import (
    RESPONSE_400,
    RESPONSE_502,
    RESPONSE_503,
    merge_responses,
)
from api.safe_errors import LLM_UNAVAILABLE_DETAIL
from api.services.index_filter_bridge import index_filter_from_request
from api.services.org_query import (
    finalize_scoped_answer,
    org_generate_payload,
    prepare_org_generate,
    run_org_generate,
    stream_org_generate_tokens,
)
from local_rag.generation.status import RETRIEVAL_NO_LLM_STATUSES
from local_rag.logger import log, log_context
from local_rag.org.isolation import OrgIsolationError
from local_rag.security.api_key_registry import get_request_api_key_scope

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


def _where_from_request(
    req: GenerateRequest,
    *,
    org_id: str,
    project_ids: list[str],
) -> dict | None:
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


def _emit_generate_usage(org_id: str) -> None:
    from api.middleware.usage_metering import emit_usage_event

    emit_usage_event(org_id=org_id, event_type="generate", metadata={"route": "legacy"})


@router.post("/generate", responses=merge_responses(RESPONSE_400, RESPONSE_502, RESPONSE_503))
async def generate_answer(
    req: GenerateRequest,
    org_id: Annotated[str, Depends(legacy_org_from_header)],
) -> dict[str, Any]:
    """Legacy generate route. Uses the org-scoped reader, structure check, and manifest."""
    _assert_legacy_generate_allowed()
    with org_scoped_execution(org_id) as scope:
        with log_context(phase="generate"):
            log.info("Generate: q=%d chars org=%s", len(req.question), org_id)
            where = _where_from_request(req, org_id=org_id, project_ids=scope.project_ids)
            try:
                payload = await run_org_generate(
                    scope,
                    question=req.question,
                    max_results=req.max_results,
                    where=where,
                    query_variants=req.query_variants or None,
                )
            except OrgIsolationError as exc:
                raise_from_exception(exc, status_code=403)
            except ValueError as exc:
                log.warning("Generate: pipeline validation error: %s", exc)
                raise_from_exception(exc, status_code=400)
            except Exception as exc:
                log.warning("Generate: pipeline failed org=%s: %s", org_id, exc)
                raise HTTPException(status_code=502, detail=LLM_UNAVAILABLE_DETAIL) from exc
    _emit_generate_usage(org_id)
    return payload


@router.post("/generate/stream", responses=RESPONSE_503)
async def generate_answer_stream(
    req: GenerateRequest,
    org_id: Annotated[str, Depends(legacy_org_from_header)],
) -> StreamingResponse:
    """Legacy generate stream. Retrieval and generation stay inside the org scope."""
    _assert_legacy_generate_allowed()
    log.info("Generate stream: q=%d chars org=%s", len(req.question), org_id)

    async def event_stream():
        try:
            with org_scoped_execution(org_id) as scope:
                where = _where_from_request(req, org_id=org_id, project_ids=scope.project_ids)
                ctx = prepare_org_generate(
                    scope,
                    question=req.question,
                    max_results=req.max_results,
                    where=where,
                    query_variants=req.query_variants or None,
                )
                if ctx.search_outcome.status in RETRIEVAL_NO_LLM_STATUSES:
                    payload = org_generate_payload(
                        question=req.question,
                        ctx=ctx,
                        answer="Information not found in knowledge base.",
                        generation_ms=0.0,
                        org_id=scope.org_id,
                        scope_node_id=scope.scope_node_id,
                    )
                    yield f"data: {json.dumps({'type': 'done', **payload})}\n\n"
                    return
                started = time.perf_counter()
                answer_parts: list[str] = []
                async for token in stream_org_generate_tokens(
                    ctx,
                    question=req.question,
                    org_id=scope.org_id,
                    scope_node_id=scope.scope_node_id,
                ):
                    answer_parts.append(token)
                    yield f"data: {json.dumps({'type': 'token', 'text': token})}\n\n"
                answer = finalize_scoped_answer(answer_parts, ctx)
                generation_ms = (time.perf_counter() - started) * 1000
                payload = org_generate_payload(
                    question=req.question,
                    ctx=ctx,
                    answer=answer,
                    generation_ms=generation_ms,
                    org_id=scope.org_id,
                    scope_node_id=scope.scope_node_id,
                )
                yield f"data: {json.dumps({'type': 'done', **payload})}\n\n"
                _emit_generate_usage(org_id)
        except OrgIsolationError as exc:
            log.warning("Generate stream isolation error org=%s: %s", org_id, exc)
            yield f"data: {json.dumps({'type': 'error', 'error': 'Organization isolation error.'})}\n\n"
        except Exception:
            log.exception("Generate stream failed")
            yield f"data: {json.dumps({'type': 'error', 'error': 'Generation failed. Check server logs.'})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
