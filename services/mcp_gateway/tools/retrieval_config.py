"""MCP tools for organization retrieval tuning configuration."""

from __future__ import annotations

import json
import threading
from typing import Any

from api.services import org_retrieval_config_service as retrieval_svc
from services.mcp_gateway.rbac import assert_mcp_org_reader, assert_mcp_org_settings_admin
from services.mcp_gateway.tools._common import ensure_ready, format_json, mcp_audit, require_postgres, resolve_org


def _get_retrieval_config_impl(startup_done: threading.Event, org_id: str = "") -> str:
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
        payload = retrieval_svc.get_org_retrieval_config(oid)
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_get_retrieval_config", oid)
    return format_json(payload)


def _set_retrieval_config_impl(
    startup_done: threading.Event,
    org_id: str = "",
    values_json: str = "",
    reset_to_platform_defaults: bool = False,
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
    values: dict[str, str] | None = None
    if (values_json or "").strip():
        try:
            parsed = json.loads(values_json)
        except json.JSONDecodeError as exc:
            return f"[ERROR] values_json invalid: {exc}"
        if not isinstance(parsed, dict):
            return "[ERROR] values_json must be a JSON object"
        values = {str(k): str(v) for k, v in parsed.items()}
    try:
        payload = retrieval_svc.patch_org_retrieval_config(
            oid,
            values=values,
            reset_to_platform_defaults=reset_to_platform_defaults,
        )
    except ValueError as exc:
        return f"[ERROR] {exc}"
    except Exception as exc:
        return f"[ERROR] {exc}"
    mcp_audit("mcp_set_retrieval_config", oid, reset=reset_to_platform_defaults)
    return format_json(payload)


def register(mcp: Any, *, startup_done: threading.Event) -> None:
    @mcp.tool()
    def get_retrieval_config(org_id: str = "") -> str:
        """Get effective retrieval tuning configuration for an organization."""
        return _get_retrieval_config_impl(startup_done, org_id)

    @mcp.tool()
    def set_retrieval_config(
        org_id: str = "",
        values_json: str = "",
        reset_to_platform_defaults: bool = False,
    ) -> str:
        """Patch org retrieval tuning (settings admin). Pass values_json as a JSON object string."""
        return _set_retrieval_config_impl(startup_done, org_id, values_json, reset_to_platform_defaults)
