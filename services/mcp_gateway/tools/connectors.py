"""MCP tools for organization document connectors."""

from __future__ import annotations

import json
import threading
from typing import Any

from api.services import org_connector_catalog_service as connector_svc
from services.mcp_gateway.tools._common import (
    format_json,
    mcp_audit,
    parse_json_object,
    require_mcp_admin_org,
    require_mcp_reader_org,
    require_postgres,
)


def _list_org_connectors_impl(startup_done: threading.Event, org_id: str = "") -> str:
    oid, err = require_mcp_reader_org(startup_done, org_id)
    if err:
        return err
    if msg := require_postgres():
        return msg
    try:
        payload = connector_svc.list_connectors(oid)
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_list_org_connectors", oid)
    return format_json(payload)


def _parse_optional_credentials_json(
    credentials_json: str,
) -> tuple[dict[str, Any] | None, str | None]:
    if not (credentials_json or "").strip():
        return None, None
    return parse_json_object(credentials_json, "credentials_json")


def _parse_connector_create_inputs(
    connector_type: str,
    display_name: str,
    config_json: str,
    credentials_json: str,
    enabled: str,
) -> tuple[str, str, dict[str, Any], dict[str, Any] | None, bool] | str:
    ctype = (connector_type or "").strip()
    name = (display_name or "").strip()
    if not ctype:
        return "[ERROR] connector_type is required"
    if not name:
        return "[ERROR] display_name is required"
    config, err = parse_json_object(config_json, "config_json")
    if err:
        return err
    credentials, err = _parse_optional_credentials_json(credentials_json)
    if err:
        return err
    enabled_value = (enabled or "true").strip().lower() not in {"0", "false", "no"}
    return ctype, name, config, credentials, enabled_value


def _create_org_connector_impl(
    startup_done: threading.Event,
    org_id: str = "",
    connector_type: str = "",
    display_name: str = "",
    config_json: str = "",
    credentials_json: str = "",
    enabled: str = "true",
) -> str:
    oid, err = require_mcp_admin_org(startup_done, org_id)
    if err:
        return err
    if msg := require_postgres():
        return msg
    parsed = _parse_connector_create_inputs(
        connector_type, display_name, config_json, credentials_json, enabled,
    )
    if isinstance(parsed, str):
        return parsed
    ctype, name, config, credentials, enabled_value = parsed
    try:
        payload = connector_svc.create_connector(
            oid,
            connector_type=ctype,
            display_name=name,
            config=config,
            credentials=credentials,
            enabled=enabled_value,
        )
    except ValueError as exc:
        return f"[ERROR] {exc}"
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_create_org_connector", oid, connector_type=ctype)
    return format_json(payload)


def _sync_connector_with_project(oid: str, cid: str, pid: str, clean_first: bool) -> dict[str, Any]:
    from api.constants import PROJECT_NOT_FOUND_DETAIL
    from api.routes.project_ingest import project_folder_ingest_runner

    job, lock, run_ingest = project_folder_ingest_runner(pid, org_id=oid)
    return connector_svc.sync_connector(
        oid,
        cid,
        project_id=pid,
        clean_first=clean_first,
        run_ingest=run_ingest,
        job_lock=lock,
        job_state=job,
        project_not_found_detail=PROJECT_NOT_FOUND_DETAIL,
    )


def _sync_org_connector_impl(
    startup_done: threading.Event,
    org_id: str = "",
    connector_id: str = "",
    project_id: str = "",
    clean_first: bool = False,
) -> str:
    oid, err = require_mcp_admin_org(startup_done, org_id)
    if err:
        return err
    if msg := require_postgres():
        return msg
    cid = (connector_id or "").strip()
    if not cid:
        return "[ERROR] connector_id is required"
    pid = (project_id or "").strip() or None
    try:
        if pid:
            payload = _sync_connector_with_project(oid, cid, pid, clean_first)
        else:
            payload = connector_svc.sync_connector(oid, cid)
    except ValueError as exc:
        return f"[ERROR] {exc}"
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_sync_org_connector", oid, connector_id=cid, project_id=pid or "")
    return format_json(payload)


def register(mcp: Any, *, startup_done: threading.Event) -> None:
    @mcp.tool()
    def list_org_connectors(org_id: str = "") -> str:
        """List document connectors configured for an organization."""
        return _list_org_connectors_impl(startup_done, org_id)

    @mcp.tool()
    def create_org_connector(
        org_id: str = "",
        connector_type: str = "",
        display_name: str = "",
        config_json: str = "",
        credentials_json: str = "",
        enabled: str = "true",
    ) -> str:
        """Create a document connector for an organization (org admin)."""
        return _create_org_connector_impl(
            startup_done,
            org_id,
            connector_type,
            display_name,
            config_json,
            credentials_json,
            enabled,
        )

    @mcp.tool()
    def sync_org_connector(
        org_id: str = "",
        connector_id: str = "",
        project_id: str = "",
        clean_first: bool = False,
    ) -> str:
        """Sync files from a document connector (org admin). Optionally ingest into a project."""
        return _sync_org_connector_impl(startup_done, org_id, connector_id, project_id, clean_first)
