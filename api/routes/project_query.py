"""Per-project search and generate endpoints."""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from api.deps.org_scope import require_project_reader_in_org
from api.middleware.usage_metering import schedule_usage_event
from api.models import SearchRequest
from api.openapi_responses import RESPONSE_404, RESPONSE_503, merge_responses
from api.routes.generate import GenerateRequest
from api.services.project_generate import project_generate_event_stream, run_project_generate
from api.services.project_search import run_project_search
from local_rag.logger import log
from local_rag.org.context import get_active_org_id

_QUERY_ROUTE_ERROR_LOG = "[generation] Query route error project=%s: %s"

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.post(
    "/{project_id}/search",
    responses=merge_responses(RESPONSE_404, RESPONSE_503),
)
async def search_project(
    project_id: Annotated[str, Depends(require_project_reader_in_org)],
    req: SearchRequest,
) -> dict:
    try:
        payload = await asyncio.to_thread(run_project_search, project_id, req)
    except Exception as exc:
        log.warning(_QUERY_ROUTE_ERROR_LOG, project_id, exc)
        raise
    usage = payload.get("metadata", {}).get("usage", {}) if isinstance(payload.get("metadata"), dict) else {}
    schedule_usage_event(
        org_id=get_active_org_id(),
        event_type="search",
        metadata={
            "project_id": project_id,
            "route": "project",
            "total_tokens": usage.get("total_tokens", 0),
        },
    )
    return payload


@router.post(
    "/{project_id}/generate",
    responses=merge_responses(RESPONSE_404, RESPONSE_503),
)
async def generate_project(
    project_id: Annotated[str, Depends(require_project_reader_in_org)],
    req: GenerateRequest,
) -> dict:
    try:
        payload = await run_project_generate(project_id, req)
    except Exception as exc:
        log.warning(_QUERY_ROUTE_ERROR_LOG, project_id, exc)
        raise
    schedule_usage_event(
        org_id=get_active_org_id(),
        event_type="generate",
        metadata={"project_id": project_id, "route": "project"},
    )
    return payload


@router.post(
    "/{project_id}/generate/stream",
    responses=merge_responses(RESPONSE_404, RESPONSE_503),
)
async def generate_project_stream(
    project_id: Annotated[str, Depends(require_project_reader_in_org)],
    req: GenerateRequest,
    request: Request,
) -> StreamingResponse:
    org_id = get_active_org_id()

    async def metered_stream():
        try:
            async for chunk in project_generate_event_stream(project_id, req, request=request):
                yield chunk
        except Exception as exc:
            log.warning(_QUERY_ROUTE_ERROR_LOG, project_id, exc)
            raise
        schedule_usage_event(
            org_id=org_id,
            event_type="generate",
            metadata={"project_id": project_id, "route": "project_stream"},
        )

    return StreamingResponse(
        metered_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
