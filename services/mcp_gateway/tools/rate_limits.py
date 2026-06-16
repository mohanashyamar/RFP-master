"""MCP tools for organization rate limit configuration."""

from __future__ import annotations

import threading
from typing import Any

from api.services import org_rate_limit_service as rate_svc
from services.mcp_gateway.rbac import assert_mcp_org_admin, assert_mcp_org_reader
from services.mcp_gateway.tools._common import ensure_ready, format_json, mcp_audit, require_postgres, resolve_org


def _opt_int(raw: int) -> int | None:
    return raw if raw > 0 else None


def _opt_str(raw: str) -> str | None:
    return raw if (raw or "").strip() else None


def _get_org_rate_limits_impl(startup_done: threading.Event, org_id: str = "") -> str:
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
        payload = rate_svc.get_org_rate_limits(oid)
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_get_org_rate_limits", oid)
    return format_json(payload)


def _set_org_rate_limits_impl(
    startup_done: threading.Event,
    org_id: str = "",
    general_per_minute: int = 0,
    login_per_minute: int = 0,
    ingest_start_per_minute: int = 0,
    ingest_org_start_per_minute: int = 0,
    tier: str = "",
) -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_admin(oid):
        return deny
    if msg := require_postgres():
        return msg
    try:
        payload = rate_svc.patch_org_rate_limits(
            oid,
            general_per_minute=_opt_int(general_per_minute),
            login_per_minute=_opt_int(login_per_minute),
            ingest_start_per_minute=_opt_int(ingest_start_per_minute),
            ingest_org_start_per_minute=_opt_int(ingest_org_start_per_minute),
            tier=_opt_str(tier),
        )
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_set_org_rate_limits", oid)
    return format_json(payload)


def register(mcp: Any, *, startup_done: threading.Event) -> None:
    @mcp.tool()
    def get_org_rate_limits(org_id: str = "") -> str:
        """Get effective rate limit configuration for an organization."""
        return _get_org_rate_limits_impl(startup_done, org_id)

    @mcp.tool()
    def set_org_rate_limits(
        org_id: str = "",
        general_per_minute: int = 0,
        login_per_minute: int = 0,
        ingest_start_per_minute: int = 0,
        ingest_org_start_per_minute: int = 0,
        tier: str = "",
    ) -> str:
        """Patch org rate limits (org admin). Use 0 or empty strings to leave fields unchanged."""
        return _set_org_rate_limits_impl(
            startup_done,
            org_id,
            general_per_minute,
            login_per_minute,
            ingest_start_per_minute,
            ingest_org_start_per_minute,
            tier,
        )
