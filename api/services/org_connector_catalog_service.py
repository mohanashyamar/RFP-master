"""Business logic for org document connectors."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from api.services.project_connector import run_folder_connector
from local_rag.db.org_connector_catalog_store import (
    create_org_connector,
    delete_org_connector,
    effective_org_connector_payload,
    get_org_connector,
    list_org_connectors,
    patch_org_connector_credentials,
    record_org_connector_sync,
    update_org_connector,
)
from local_rag.db.org_connector_catalog_types import SUPPORTED_CONNECTOR_TYPES
from local_rag.db.organization_store import ensure_organization
from local_rag.ingest.connectors.org_connector_registry import stage_org_connector_files, test_org_connector


def list_connectors(org_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    rows = list_org_connectors(org_id)
    return {"org_id": org_id, "connectors": [effective_org_connector_payload(row) for row in rows]}


def create_connector(
    org_id: str,
    *,
    connector_type: str,
    display_name: str,
    config: dict[str, Any] | None = None,
    credentials: dict[str, Any] | None = None,
    enabled: bool = True,
) -> dict[str, Any]:
    ensure_organization(org_id)
    ctype = (connector_type or "").strip().lower()
    if ctype not in SUPPORTED_CONNECTOR_TYPES:
        raise ValueError(f"Unsupported connector_type: {connector_type}")
    row = create_org_connector(
        org_id,
        connector_type=ctype,
        display_name=display_name,
        config=config,
        credentials_plain=credentials,
        enabled=enabled,
    )
    return effective_org_connector_payload(row)


def update_connector(
    org_id: str,
    connector_id: str,
    *,
    display_name: str | None = None,
    config: dict[str, Any] | None = None,
    enabled: bool | None = None,
) -> dict[str, Any]:
    ensure_organization(org_id)
    row = update_org_connector(
        org_id,
        connector_id,
        display_name=display_name,
        config=config,
        enabled=enabled,
    )
    return effective_org_connector_payload(row)


def patch_connector_credentials(
    org_id: str,
    connector_id: str,
    *,
    credentials: dict[str, Any] | None = None,
    clear_credentials: bool = False,
) -> dict[str, Any]:
    ensure_organization(org_id)
    row = patch_org_connector_credentials(
        org_id,
        connector_id,
        credentials_plain=credentials,
        clear_credentials=clear_credentials,
    )
    return effective_org_connector_payload(row)


def delete_connector(org_id: str, connector_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    delete_org_connector(org_id, connector_id)
    return list_connectors(org_id)


def test_connector(org_id: str, connector_id: str) -> dict[str, Any]:
    ensure_organization(org_id)
    row = get_org_connector(org_id, connector_id)
    if row is None:
        raise ValueError("Connector not found.")
    result = test_org_connector(row)
    record_org_connector_sync(org_id, connector_id, error_message=None)
    return result


def sync_connector(
    org_id: str,
    connector_id: str,
    *,
    project_id: str | None = None,
    clean_first: bool = False,
    run_ingest: Any = None,
    job_lock: Any = None,
    job_state: dict | None = None,
    project_not_found_detail: str = "Project not found.",
) -> dict[str, Any]:
    ensure_organization(org_id)
    row = get_org_connector(org_id, connector_id)
    if row is None:
        raise ValueError("Connector not found.")
    if not row.enabled:
        raise ValueError("Connector is disabled.")
    try:
        with tempfile.TemporaryDirectory(prefix="org-connector-") as tmp:
            staging = Path(tmp)
            staged, _roots = stage_org_connector_files(row, staging)
            if project_id and run_ingest is not None and job_lock is not None and job_state is not None:
                if row.connector_type != "local_folder":
                    raise ValueError("Project ingest sync is supported for local_folder connectors only.")
                source_path = str((row.config or {}).get("source_path") or "").strip()
                if not source_path:
                    raise ValueError("local_folder connector requires config.source_path")
                result = run_folder_connector(
                    project_id,
                    source_path=source_path,
                    clean_first=clean_first,
                    run_ingest=run_ingest,
                    job_lock=job_lock,
                    job_state=job_state,
                    project_not_found_detail=project_not_found_detail,
                )
                record_org_connector_sync(org_id, connector_id, error_message=None)
                return {
                    "ok": True,
                    "staged_count": len(staged),
                    "project_id": project_id,
                    **result,
                }
            record_org_connector_sync(org_id, connector_id, error_message=None)
            return {"ok": True, "staged_count": len(staged), "status": "staged"}
    except Exception as exc:
        record_org_connector_sync(org_id, connector_id, error_message=str(exc))
        raise
