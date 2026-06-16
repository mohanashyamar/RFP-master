"""MCP tools for organization member management."""

from __future__ import annotations

import threading
from typing import Any

from local_rag.logger import log
from services.mcp_gateway.rbac import assert_mcp_org_members_admin
from services.mcp_gateway.tools._common import ensure_ready, format_json, mcp_audit, require_postgres, resolve_org


def _list_org_members_impl(startup_done: threading.Event, org_id: str = "") -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_members_admin(oid):
        return deny
    if msg := require_postgres():
        return msg
    from local_rag.security.user_store import list_org_members

    payload = {"org_id": oid, "members": list_org_members(oid)}
    mcp_audit("mcp_list_org_members", oid, count=len(payload["members"]))
    return format_json(payload)


def _invite_org_member_impl(
    startup_done: threading.Event,
    org_id: str = "",
    email: str = "",
    role: str = "member",
    password: str = "",
    display_name: str = "",
) -> str:
    if msg := ensure_ready(startup_done):
        return msg
    oid, err = resolve_org(org_id)
    if err:
        return err
    if deny := assert_mcp_org_members_admin(oid):
        return deny
    if msg := require_postgres():
        return msg
    from local_rag.security.org_role_permissions import normalize_user_org_role_for_org
    from local_rag.security.user_store import (
        OrgGrant,
        create_user,
        get_user_by_email,
        get_user_by_id,
        upsert_user_org_grant,
    )
    from local_rag.workspace.loader import load_workspace

    if load_workspace().organization_by_id(oid) is None:
        return f"[ERROR] Organization not found: {oid}"
    normalized_email = (email or "").strip().lower()
    if not normalized_email:
        return "[ERROR] email is required"
    normalized_role = normalize_user_org_role_for_org(role, oid)
    existing = get_user_by_email(normalized_email)
    if existing is not None:
        if existing.is_platform_admin:
            return "[ERROR] Platform administrators cannot be org members."
        upsert_user_org_grant(existing.id, oid, normalized_role)
        user = get_user_by_id(existing.id)
        log.info("MCP org member grant upserted org_id=%s user_id=%s", oid, existing.id)
    else:
        if not (password or "").strip():
            return "[ERROR] password is required when inviting a new user"
        user = create_user(
            normalized_email,
            password,
            display_name=display_name or None,
            org_ids=[OrgGrant(org_id=oid, role=normalized_role)],
            must_change_password=True,
        )
        log.info("MCP org member invited org_id=%s user_id=%s", oid, user.id)
    payload = {
        "org_id": oid,
        "member": {
            "user_id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "role": normalized_role,
        },
    }
    mcp_audit("mcp_invite_org_member", oid, email=normalized_email)
    return format_json(payload)


def register(mcp: Any, *, startup_done: threading.Event) -> None:
    @mcp.tool()
    def list_org_members(org_id: str = "") -> str:
        """List members of an organization (org admin or members:manage role)."""
        return _list_org_members_impl(startup_done, org_id)

    @mcp.tool()
    def invite_org_member(
        org_id: str = "",
        email: str = "",
        role: str = "member",
        password: str = "",
        display_name: str = "",
    ) -> str:
        """Invite or grant org membership to a user by email (org admin)."""
        return _invite_org_member_impl(startup_done, org_id, email, role, password, display_name)
