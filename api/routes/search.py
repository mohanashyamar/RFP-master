"""
api/routes/search.py
--------------------
POST /api/search — org-scoped hybrid search (requires X-Org-Id header).

Prefer POST /api/organizations/{org_id}/search for new integrations.
"""

from __future__ import annotations

from typing import Annotated

from local_rag.logger import log, log_context
from fastapi import APIRouter, Header, HTTPException

from api.errors import raise_from_exception
from api.models import SearchRequest, SearchResponse, ChunkResult
from api.openapi_responses import RESPONSE_410, RESPONSE_503, merge_responses

router = APIRouter(prefix="/api", tags=["search"])


@router.post(
    "/search",
    summary="Search knowledge base (org-scoped)",
    responses=merge_responses(RESPONSE_503, RESPONSE_410),
)
async def search(
    req: SearchRequest,
    x_org_id: Annotated[str | None, Header(alias="X-Org-Id")] = None,
) -> SearchResponse:
    """
    Legacy route — requires ``X-Org-Id`` and queries that organization's index only.

    Prefer ``POST /api/organizations/{org_id}/search`` or workspace scoped search.
    """
    org_id = (x_org_id or "").strip()
    if not org_id:
        raise HTTPException(
            status_code=410,
            detail=(
                "Global search without organization scope is removed. "
                "Use POST /api/organizations/{org_id}/search or send header X-Org-Id."
            ),
        )
    from api.deps.api_key_scope import assert_caller_may_access_org
    from api.services.org_query import (
        OrgQueryFilters,
        build_chroma_where,
        resolve_org_scope,
        run_org_search,
    )
    from local_rag.org.isolation import OrgIsolationError

    try:
        assert_caller_may_access_org(org_id)
        scope = resolve_org_scope(org_id, None)
    except OrgIsolationError as exc:
        raise_from_exception(exc, status_code=403)
    except ValueError as exc:
        raise_from_exception(exc, status_code=404)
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
    )
    where = build_chroma_where(filters, org_id, scope.project_ids)
    with log_context(phase="search"):
        log.info("Org-scoped search (legacy /api/search): org_id=%s", org_id)
        payload = run_org_search(
            scope,
            query=req.query.strip(),
            max_results=req.max_results,
            where=where,
            query_variants=req.query_variants or None,
        )
    results = payload.get("results") or []
    chunks = [
        ChunkResult(
            document=r.get("document", ""),
            source=r.get("source", ""),
            doc_type="",
            page="",
            vector_score=float(r.get("score") or 0.0),
            rerank_score=float(r.get("score") or 0.0),
        )
        for r in results
    ]
    meta = payload.get("metadata") or {}
    from api.middleware.usage_metering import emit_usage_event

    emit_usage_event(org_id=org_id, event_type="search", metadata={"route": "legacy"})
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
