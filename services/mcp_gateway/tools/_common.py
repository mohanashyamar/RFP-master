"""Shared helpers for MCP admin tools."""

from __future__ import annotations

import json
import threading
from typing import Any

from local_rag.org.request_scope import resolve_effective_org_id
from services.mcp_gateway.rbac import assert_mcp_org_scoped_credential


MCP_LOADING_MESSAGE = "[LOADING] MCP gateway is still starting."


def ensure_ready(startup_done: threading.Event) -> str | None:
    if not startup_done.is_set():
        return MCP_LOADING_MESSAGE
    return None


def resolve_org(org_id: str) -> tuple[str | None, str | None]:
    try:
        oid = resolve_effective_org_id(org_id)
    except ValueError as exc:
        return None, f"[ERROR] {exc}"
    if deny := assert_mcp_org_scoped_credential(oid):
        return None, deny
    return oid, None


def require_mcp_reader_org(
    startup_done: threading.Event,
    org_id: str,
) -> tuple[str | None, str | None]:
    from services.mcp_gateway.rbac import assert_mcp_org_reader

    if msg := ensure_ready(startup_done):
        return None, msg
    oid, err = resolve_org(org_id)
    if err:
        return None, err
    if deny := assert_mcp_org_reader(oid):
        return None, deny
    return oid, None


def require_mcp_admin_org(
    startup_done: threading.Event,
    org_id: str,
) -> tuple[str | None, str | None]:
    from services.mcp_gateway.rbac import assert_mcp_org_admin

    if msg := ensure_ready(startup_done):
        return None, msg
    oid, err = resolve_org(org_id)
    if err:
        return None, err
    if deny := assert_mcp_org_admin(oid):
        return None, deny
    return oid, None


def format_json(payload: Any) -> str:
    return json.dumps(payload, indent=2, default=str)


def mcp_audit(action: str, org_id: str, **metadata: Any) -> None:
    from local_rag.db.audit import audit_log

    audit_log(
        action=action,
        org_id=org_id,
        resource_type="mcp_admin",
        metadata=metadata,
    )


def parse_json_object(raw: str, label: str) -> tuple[dict[str, Any] | None, str | None]:
    """Parse a JSON object string; return (dict, None) or (None, error message)."""
    text = (raw or "").strip()
    if not text:
        return {}, None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, f"[ERROR] {label} invalid: {exc}"
    if not isinstance(parsed, dict):
        return None, f"[ERROR] {label} must be a JSON object"
    return parsed, None


def require_postgres() -> str | None:
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        return "[ERROR] PROJECT_STORE=postgres and DATABASE_URL are required."
    return None
