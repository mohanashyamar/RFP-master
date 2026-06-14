"""Organization-scoped document connector routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.deps.org_request import require_org_path_admin, require_org_path_reader
from api.openapi_responses import RESPONSE_ORG_POSTGRES
from api.services import org_connector_catalog_service as connector_svc

router = APIRouter(prefix="/api/organizations", tags=["organizations", "connectors"])


class OrgConnectorCreateRequest(BaseModel):
    connector_type: str = Field(min_length=1, max_length=32)
    display_name: str = Field(min_length=1, max_length=128)
    config: dict[str, Any] = Field(default_factory=dict)
    credentials: dict[str, Any] | None = None
    enabled: bool = True


class OrgConnectorUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=128)
    config: dict[str, Any] | None = None
    enabled: bool | None = None


class OrgConnectorCredentialsRequest(BaseModel):
    credentials: dict[str, Any] | None = None
    clear_credentials: bool = False


class OrgConnectorSyncRequest(BaseModel):
    project_id: str | None = Field(default=None, max_length=128)
    clean_first: bool = False


def _require_postgres() -> None:
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=501,
            detail="PROJECT_STORE=postgres is required for org connectors.",
        )


def _handle_value_error(exc: ValueError) -> None:
    raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{org_id}/connectors", responses=RESPONSE_ORG_POSTGRES)
async def list_org_connectors(
    org_id: Annotated[str, Depends(require_org_path_reader)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(connector_svc.list_connectors, org_id)


@router.post("/{org_id}/connectors", responses=RESPONSE_ORG_POSTGRES)
async def create_org_connector(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    body: OrgConnectorCreateRequest,
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(
            connector_svc.create_connector,
            org_id,
            connector_type=body.connector_type,
            display_name=body.display_name,
            config=body.config,
            credentials=body.credentials,
            enabled=body.enabled,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.patch("/{org_id}/connectors/{connector_id}", responses=RESPONSE_ORG_POSTGRES)
async def update_org_connector(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    connector_id: str,
    body: OrgConnectorUpdateRequest,
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(
            connector_svc.update_connector,
            org_id,
            connector_id,
            display_name=body.display_name,
            config=body.config,
            enabled=body.enabled,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.patch("/{org_id}/connectors/{connector_id}/credentials", responses=RESPONSE_ORG_POSTGRES)
async def patch_org_connector_credentials(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    connector_id: str,
    body: OrgConnectorCredentialsRequest,
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(
            connector_svc.patch_connector_credentials,
            org_id,
            connector_id,
            credentials=body.credentials,
            clear_credentials=body.clear_credentials,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.delete("/{org_id}/connectors/{connector_id}", responses=RESPONSE_ORG_POSTGRES)
async def delete_org_connector(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    connector_id: str,
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(connector_svc.delete_connector, org_id, connector_id)


@router.post("/{org_id}/connectors/{connector_id}/test", responses=RESPONSE_ORG_POSTGRES)
async def test_org_connector(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    connector_id: str,
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(connector_svc.test_connector, org_id, connector_id)
    except ValueError as exc:
        _handle_value_error(exc)


@router.post("/{org_id}/connectors/{connector_id}/sync", responses=RESPONSE_ORG_POSTGRES)
async def sync_org_connector(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    connector_id: str,
    body: OrgConnectorSyncRequest,
) -> dict[str, Any]:
    _require_postgres()
    try:
        if body.project_id:
            from api.constants import PROJECT_NOT_FOUND_DETAIL
            from api.routes.project_ingest import project_folder_ingest_runner

            job, lock, run_ingest = project_folder_ingest_runner(body.project_id, org_id=org_id)
            return await asyncio.to_thread(
                connector_svc.sync_connector,
                org_id,
                connector_id,
                project_id=body.project_id,
                clean_first=body.clean_first,
                run_ingest=run_ingest,
                job_lock=lock,
                job_state=job,
                project_not_found_detail=PROJECT_NOT_FOUND_DETAIL,
            )
        return await asyncio.to_thread(connector_svc.sync_connector, org_id, connector_id)
    except ValueError as exc:
        _handle_value_error(exc)
