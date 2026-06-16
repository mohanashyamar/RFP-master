"""MCP tool RBAC helpers (adapt FastAPI org_role checks to string errors)."""

from __future__ import annotations

from fastapi import HTTPException

from api.deps.org_role import (
    require_org_admin,
    require_org_ingest_admin,
    require_org_member,
    require_org_members_admin,
    require_org_reader,
    require_org_settings_admin,
)


def _format_forbidden(exc: HTTPException) -> str:
    detail = exc.detail
    if isinstance(detail, dict):
        message = str(detail.get("detail") or detail.get("message") or "Forbidden")
    else:
        message = str(detail)
    return f"[FORBIDDEN] {message}"


def _guard(check) -> str | None:
    try:
        check()
        return None
    except HTTPException as exc:
        if exc.status_code != 403:
            raise
        return _format_forbidden(exc)


def assert_mcp_org_reader(org_id: str) -> str | None:
    return _guard(lambda: require_org_reader(org_id))


def assert_mcp_org_admin(org_id: str) -> str | None:
    return _guard(lambda: require_org_admin(org_id))


def assert_mcp_org_member(org_id: str) -> str | None:
    return _guard(lambda: require_org_member(org_id))


def assert_mcp_org_members_admin(org_id: str) -> str | None:
    return _guard(lambda: require_org_members_admin(org_id))


def assert_mcp_org_settings_admin(org_id: str) -> str | None:
    return _guard(lambda: require_org_settings_admin(org_id))


def assert_mcp_org_ingest_admin(org_id: str) -> str | None:
    return _guard(lambda: require_org_ingest_admin(org_id))


def assert_mcp_org_scoped_credential(org_id: str) -> str | None:
    """Reject platform-scoped API keys on org-level MCP tools (JWT users unaffected)."""
    from local_rag.org.isolation import OrgIsolationError
    from local_rag.security.org_scoped_credential import assert_org_scoped_api_key

    try:
        assert_org_scoped_api_key(org_id)
    except OrgIsolationError as exc:
        return f"[FORBIDDEN] {exc}"
    return None
