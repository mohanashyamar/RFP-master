"""Project runtime lifecycle: start, stop, and status."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.deps.org_scope import require_project_in_org
from api.openapi_responses import RESPONSE_404, RESPONSE_409, merge_responses
from api.services.project_runtime import get_registry
from local_rag.project.loader import load_manifest

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectRuntimeStatusResponse(BaseModel):
    running: bool
    chunk_count: int = 0
    embedding_model: str = ""
    db_path: str = ""
    collection_name: str = ""
    cache_warning: bool = False


class ProjectStartStopResponse(BaseModel):
    status: str
    project_id: str


@router.post(
    "/{project_id}/start",
    response_model=ProjectStartStopResponse,
    responses=merge_responses(RESPONSE_404, RESPONSE_409),
)
async def start_project(
    project_id: Annotated[str, Depends(require_project_in_org)],
) -> ProjectStartStopResponse:
    if load_manifest(project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    registry = get_registry()
    if registry.is_running(project_id):
        raise HTTPException(status_code=409, detail="Project is already running.")
    try:
        started = registry.start(project_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Project not found.") from None
    if not started:
        raise HTTPException(status_code=409, detail="Project is already running.")
    return ProjectStartStopResponse(status="started", project_id=project_id)


@router.post(
    "/{project_id}/stop",
    response_model=ProjectStartStopResponse,
    responses=RESPONSE_404,
)
async def stop_project(
    project_id: Annotated[str, Depends(require_project_in_org)],
) -> ProjectStartStopResponse:
    if not get_registry().stop(project_id):
        raise HTTPException(status_code=404, detail="Project is not running.")
    return ProjectStartStopResponse(status="stopped", project_id=project_id)


@router.get(
    "/{project_id}/runtime-status",
    response_model=ProjectRuntimeStatusResponse,
)
async def project_runtime_status(
    project_id: Annotated[str, Depends(require_project_in_org)],
) -> ProjectRuntimeStatusResponse:
    data = get_registry().runtime_status(project_id)
    return ProjectRuntimeStatusResponse(**data)
