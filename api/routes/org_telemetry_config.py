"""Organization-scoped telemetry export configuration routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.deps.org_request import require_org_path_reader, require_org_path_settings_admin
from api.openapi_responses import RESPONSE_ORG_POSTGRES
from api.services import org_telemetry_config_service as telemetry_svc

router = APIRouter(prefix="/api/organizations", tags=["organizations", "telemetry"])


class OrgTelemetryPatchRequest(BaseModel):
    enabled: bool | None = None
    otlp_endpoint: str | None = Field(default=None, max_length=2048)
    service_name: str | None = Field(default=None, max_length=128)
    headers: dict[str, str] | None = None
    clear_headers: bool = False


def _require_postgres() -> None:
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=501,
            detail="PROJECT_STORE=postgres is required for org telemetry configuration.",
        )


def _handle_value_error(exc: ValueError) -> None:
    raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{org_id}/telemetry", responses=RESPONSE_ORG_POSTGRES)
async def get_org_telemetry(
    org_id: Annotated[str, Depends(require_org_path_reader)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(telemetry_svc.get_org_telemetry, org_id)


@router.patch("/{org_id}/telemetry", responses=RESPONSE_ORG_POSTGRES)
async def patch_org_telemetry(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
    body: OrgTelemetryPatchRequest,
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(
            telemetry_svc.patch_org_telemetry,
            org_id,
            enabled=body.enabled,
            otlp_endpoint=body.otlp_endpoint,
            service_name=body.service_name,
            headers=body.headers,
            clear_headers=body.clear_headers,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.delete("/{org_id}/telemetry", responses=RESPONSE_ORG_POSTGRES)
async def delete_org_telemetry(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(telemetry_svc.delete_org_telemetry, org_id)
