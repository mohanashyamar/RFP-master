"""Organization-scoped ingest configuration routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.deps.admin import require_platform_admin
from api.deps.org_request import require_org_path_ingest_admin, require_org_path_reader
from api.openapi_responses import RESPONSE_ORG_POSTGRES
from api.services import org_ingest_config_service as ingest_svc

router = APIRouter(prefix="/api/organizations", tags=["organizations", "ingest-config"])
admin_router = APIRouter(prefix="/api/admin/organizations", tags=["admin", "ingest-config"])


class OrgIngestConfigPatchRequest(BaseModel):
    chunk_quota: int | None = Field(default=None, ge=0)
    max_file_bytes: int | None = Field(default=None, ge=1024)
    max_section_bytes: int | None = Field(default=None, ge=1024)
    max_concurrent_jobs: int | None = Field(default=None, ge=1, le=100)
    max_files_per_start: int | None = Field(default=None, ge=1, le=100_000)
    max_staged_bytes: int | None = Field(default=None, ge=1)
    allowed_extensions: list[str] | None = None
    clear_allowed_extensions: bool = False
    reset_to_platform_defaults: bool = False


def _require_postgres() -> None:
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=501,
            detail="PROJECT_STORE=postgres is required for org ingest configuration.",
        )


def _handle_value_error(exc: ValueError) -> None:
    raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{org_id}/ingest-config", responses=RESPONSE_ORG_POSTGRES)
async def get_org_ingest_config(
    org_id: Annotated[str, Depends(require_org_path_reader)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(ingest_svc.get_org_ingest_config, org_id)


@admin_router.get("/{org_id}/ingest-config", responses=RESPONSE_ORG_POSTGRES)
async def admin_get_org_ingest_config(
    org_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(ingest_svc.get_org_ingest_config, org_id)


@admin_router.patch("/{org_id}/ingest-config", responses=RESPONSE_ORG_POSTGRES)
async def admin_patch_org_ingest_config(
    org_id: str,
    body: OrgIngestConfigPatchRequest,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(
            ingest_svc.patch_org_ingest_config,
            org_id,
            chunk_quota=body.chunk_quota,
            max_file_bytes=body.max_file_bytes,
            max_section_bytes=body.max_section_bytes,
            max_concurrent_jobs=body.max_concurrent_jobs,
            max_files_per_start=body.max_files_per_start,
            max_staged_bytes=body.max_staged_bytes,
            allowed_extensions=body.allowed_extensions,
            clear_allowed_extensions=body.clear_allowed_extensions,
            reset_to_platform_defaults=body.reset_to_platform_defaults,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.patch("/{org_id}/ingest-config", responses=RESPONSE_ORG_POSTGRES)
async def patch_org_ingest_config(
    org_id: Annotated[str, Depends(require_org_path_ingest_admin)],
    body: OrgIngestConfigPatchRequest,
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(
            ingest_svc.patch_org_ingest_config,
            org_id,
            chunk_quota=body.chunk_quota,
            max_file_bytes=body.max_file_bytes,
            max_section_bytes=body.max_section_bytes,
            max_concurrent_jobs=body.max_concurrent_jobs,
            max_files_per_start=body.max_files_per_start,
            max_staged_bytes=body.max_staged_bytes,
            allowed_extensions=body.allowed_extensions,
            clear_allowed_extensions=body.clear_allowed_extensions,
            reset_to_platform_defaults=body.reset_to_platform_defaults,
        )
    except ValueError as exc:
        _handle_value_error(exc)
