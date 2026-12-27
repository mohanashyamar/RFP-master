"""
api/routes/search.py
--------------------
POST /api/search — org-scoped hybrid search (requires X-Org-Id header).

Prefer POST /api/organizations/{org_id}/search for new integrations.
"""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from local_rag.logger import log, log_context
from local_rag.security.api_key_registry import get_request_api_key_scope

from api.deps.org_request import legacy_org_from_header, org_scoped_execution
from api.errors import raise_from_exception
from api.models import SearchRequest, SearchResponse, ChunkResult
from api.openapi_responses import RESPONSE_410, RESPONSE_503, merge_responses

router = APIRouter(prefix="/api", tags=["search"])


def _assert_legacy_search_allowed() -> None:
    scope = get_request_api_key_scope()
    if scope is None or "*" in scope:
        return
    raise HTTPException(
        status_code=403,
        detail=(
            "Legacy /api/search endpoint is disabled for org-scoped API keys. "
            "Use /api/projects/{project_id}/search or /api/organizations/{org_id}/search."
        ),
    )


@router.post(
    "/search",
    summary="Search knowledge base (org-scoped)",
    responses=merge_responses(RESPONSE_503, RESPONSE_410),
)
async def search(
    req: SearchRequest,
    org_id: Annotated[str, Depends(legacy_org_from_header)],
) -> SearchResponse:
    """
    Legacy route — requires ``X-Org-Id`` and queries that organization's index only.

    Prefer ``POST /api/organizations/{org_id}/search`` or workspace scoped search.
    """
    from api.services.org_query import (
        OrgQueryFilters,
        build_chroma_where,
        run_org_search,
    )
    from local_rag.org.isolation import OrgIsolationError

    _assert_legacy_search_allowed()
    with org_scoped_execution(org_id) as scope:
        filters = OrgQueryFilters(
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
        where = build_chroma_where(filters, org_id, scope.project_ids)
        with log_context(phase="search"):
            log.info("Org-scoped search (legacy /api/search): org_id=%s", org_id)
            try:
                payload = await asyncio.to_thread(
                    run_org_search,
                    scope,
                    query=req.query.strip(),
                    max_results=req.max_results,
                    where=where,
                    query_variants=req.query_variants or None,
                )
            except OrgIsolationError as exc:
                raise_from_exception(exc, status_code=403)
            except ValueError as exc:
                raise_from_exception(exc, status_code=404)
    results = payload.get("results") or []
    chunks = [
        ChunkResult(
            document=r.get("document", ""),
            source=r.get("source", ""),
            doc_type=str(r.get("doc_type") or ""),
            page=r.get("page", ""),
            vector_score=float(r.get("vector_score", r.get("score")) or 0.0),
            rerank_score=float(r.get("rerank_score", r.get("score")) or 0.0),
            chunk_id=str(r.get("chunk_id") or ""),
            bboxes=list(r.get("bboxes") or []),
            section_heading=str(r.get("section_heading") or ""),
        )
        for r in results
    ]
    meta = payload.get("metadata") or {}
    from api.middleware.usage_metering import schedule_usage_event

    schedule_usage_event(org_id=org_id, event_type="search", metadata={"route": "legacy"})
    return SearchResponse(
        query=req.query,
        status=str(payload.get("status") or "ok"),
        message=str(payload.get("message") or ""),
        results=chunks,
        total_found=len(chunks),
        metadata={
            "org_id": org_id,
            "bm25_stale": meta.get("bm25_stale", False),
        },
        debug_results=[],
    )
