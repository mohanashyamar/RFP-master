"""MCP tools for organization telemetry export configuration."""

from __future__ import annotations

import json
import threading
from typing import Any

from api.services import org_telemetry_config_service as telemetry_svc
from services.mcp_gateway.rbac import assert_mcp_org_reader, assert_mcp_org_settings_admin
from services.mcp_gateway.tools._common import ensure_ready, format_json, mcp_audit, require_postgres, resolve_org


def _opt_str(raw: str) -> str | None:
    return raw if (raw or "").strip() else None


def _opt_bool(raw: str) -> bool | None:
    value = (raw or "").strip().lower()
    if not value:
        return None
    if value in {"1", "true", "yes"}:
        return True
    if value in {"0", "false", "no"}:
        return False
    return None


def _get_org_telemetry_impl(startup_done: threading.Event, org_id: str = "") -> str:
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
        payload = telemetry_svc.get_org_telemetry(oid)
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_get_org_telemetry", oid)
    return format_json(payload)


def _set_org_telemetry_impl(
    startup_done: threading.Event,
    org_id: str = "",
    enabled: str = "",
    otlp_endpoint: str = "",
    service_name: str = "",
    headers_json: str = "",
    clear_headers: bool = False,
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
    headers: dict[str, str] | None = None
    if (headers_json or "").strip():
        try:
            parsed = json.loads(headers_json)
        except json.JSONDecodeError as exc:
            return f"[ERROR] headers_json invalid: {exc}"
        if not isinstance(parsed, dict):
            return "[ERROR] headers_json must be a JSON object"
        headers = {str(k): str(v) for k, v in parsed.items()}
    try:
        payload = telemetry_svc.patch_org_telemetry(
            oid,
            enabled=_opt_bool(enabled),
            otlp_endpoint=_opt_str(otlp_endpoint),
            service_name=_opt_str(service_name),
            headers=headers,
            clear_headers=clear_headers,
        )
    except ValueError as exc:
        return f"[ERROR] {exc}"
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_set_org_telemetry", oid)
    return format_json(payload)


def register(mcp: Any, *, startup_done: threading.Event) -> None:
    @mcp.tool()
    def get_org_telemetry(org_id: str = "") -> str:
        """Get OTLP telemetry export configuration for an organization."""
        return _get_org_telemetry_impl(startup_done, org_id)

    @mcp.tool()
    def set_org_telemetry(
        org_id: str = "",
        enabled: str = "",
        otlp_endpoint: str = "",
        service_name: str = "",
        headers_json: str = "",
        clear_headers: bool = False,
    ) -> str:
        """Patch org telemetry settings (settings admin). Empty strings leave fields unchanged."""
        return _set_org_telemetry_impl(
            startup_done,
            org_id,
            enabled,
            otlp_endpoint,
            service_name,
            headers_json,
            clear_headers,
        )
