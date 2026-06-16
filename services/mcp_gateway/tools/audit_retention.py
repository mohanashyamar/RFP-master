"""MCP tools for organization audit log retention configuration."""

from __future__ import annotations

import threading
from typing import Any

from api.services import org_audit_retention_service as audit_svc
from services.mcp_gateway.rbac import assert_mcp_org_reader, assert_mcp_org_settings_admin
from services.mcp_gateway.tools._common import ensure_ready, format_json, mcp_audit, require_postgres, resolve_org


def _get_org_audit_retention_impl(startup_done: threading.Event, org_id: str = "") -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_reader(oid):
        return deny
    if msg := require_postgres():
        return msg
    try:
        payload = audit_svc.get_audit_retention(oid)
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_get_org_audit_retention", oid)
    return format_json(payload)


def _set_org_audit_retention_impl(
    startup_done: threading.Event,
    org_id: str = "",
    audit_retention_days: int = 0,
) -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_settings_admin(oid):
        return deny
    if msg := require_postgres():
        return msg
    days = audit_retention_days if audit_retention_days > 0 else None
    try:
        payload = audit_svc.patch_audit_retention(oid, audit_retention_days=days)
    except ValueError as exc:
        return f"[ERROR] {exc}"
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_set_org_audit_retention", oid, days=days)
    return format_json(payload)


def register(mcp: Any, *, startup_done: threading.Event) -> None:
    @mcp.tool()
    def get_org_audit_retention(org_id: str = "") -> str:
        """Get audit log retention policy for an organization."""
        return _get_org_audit_retention_impl(startup_done, org_id)

    @mcp.tool()
    def set_org_audit_retention(org_id: str = "", audit_retention_days: int = 0) -> str:
        """Patch org audit retention days (settings admin). Use 0 to leave unchanged."""
        return _set_org_audit_retention_impl(startup_done, org_id, audit_retention_days)
