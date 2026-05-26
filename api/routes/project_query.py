"""Per-project search and generate endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from api.deps.org_scope import require_project_in_org
from api.models import SearchRequest
from api.openapi_responses import RESPONSE_404, RESPONSE_503, merge_responses
from api.routes.generate import GenerateRequest
from api.services.project_generate import project_generate_event_stream, run_project_generate
from api.services.project_search import run_project_search

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.post(
    "/{project_id}/search",
    responses=merge_responses(RESPONSE_404, RESPONSE_503),
)
async def search_project(
    project_id: Annotated[str, Depends(require_project_in_org)],
    req: SearchRequest,
) -> dict:
    return run_project_search(project_id, req)


@router.post(
    "/{project_id}/generate",
    responses=merge_responses(RESPONSE_404, RESPONSE_503),
)
async def generate_project(
    project_id: Annotated[str, Depends(require_project_in_org)],
    req: GenerateRequest,
) -> dict:
    return await run_project_generate(project_id, req)


@router.post(
    "/{project_id}/generate/stream",
    responses=merge_responses(RESPONSE_404, RESPONSE_503),
)
async def generate_project_stream(
    project_id: Annotated[str, Depends(require_project_in_org)],
    req: GenerateRequest,
) -> StreamingResponse:
    return StreamingResponse(
        project_generate_event_stream(project_id, req),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
