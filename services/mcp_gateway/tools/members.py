"""MCP tools for organization member management."""

from __future__ import annotations

import threading
from typing import Any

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
    from api.services.org_invitation_service import InvitationRejected, create_org_invitation

    try:
        payload = create_org_invitation(oid, email=email, role=role, invited_by=None)
    except InvitationRejected as exc:
        return f"[ERROR] {exc.detail}"
    mcp_audit("mcp_invite_org_member", oid, email=(email or "").strip().lower())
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
    ) -> str:
        """Invite a user by email. Returns a one-time accept link; the invitee sets their own password or uses SSO."""
        return _invite_org_member_impl(startup_done, org_id, email, role)
