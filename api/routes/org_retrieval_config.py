"""Organization-scoped retrieval tuning configuration routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.deps.org_request import require_org_path_reader, require_org_path_settings_admin
from api.services import org_retrieval_config_service as retrieval_svc

router = APIRouter(prefix="/api/organizations", tags=["organizations", "retrieval-config"])


class OrgRetrievalPatchRequest(BaseModel):
    values: dict[str, str] | None = None
    reset_to_platform_defaults: bool = False


def _require_postgres() -> None:
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=501,
            detail="PROJECT_STORE=postgres is required for org retrieval configuration.",
        )


def _handle_value_error(exc: ValueError) -> None:
    raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{org_id}/retrieval-config")
async def get_org_retrieval_config(
    org_id: Annotated[str, Depends(require_org_path_reader)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(retrieval_svc.get_org_retrieval_config, org_id)


@router.patch("/{org_id}/retrieval-config")
async def patch_org_retrieval_config(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
    body: OrgRetrievalPatchRequest,
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(
            retrieval_svc.patch_org_retrieval_config,
            org_id,
            values=body.values,
            reset_to_platform_defaults=body.reset_to_platform_defaults,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.delete("/{org_id}/retrieval-config")
async def delete_org_retrieval_config(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(retrieval_svc.delete_org_retrieval, org_id)
