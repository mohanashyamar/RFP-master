"""Create, accept, revoke, and resend organization invitations."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from local_rag.db.org_invitation_store import (
    OrgInvitation,
    create_invitation,
    get_invitation_by_token,
    invitation_is_open,
    list_pending_invitations,
    mark_invitation_accepted,
    revoke_invitation,
    rotate_invitation_token,
)
from local_rag.logger import log
from local_rag.security.org_role_permissions import normalize_user_org_role_for_org
from local_rag.security.sso_policy import org_sso_enabled, password_login_blocked_for_org
from local_rag.security.user_store import (
    OrgGrant,
    create_user,
    create_user_without_password,
    get_user_by_email,
    get_user_org_grants,
    upsert_user_org_grant,
)
from local_rag.workspace.loader import load_workspace

INVALID_INVITATION_DETAIL = "Invitation is invalid or expired."


class InvitationRejected(Exception):
    def __init__(self, detail: str, status_code: int = 400) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def _public_ui_url() -> str:
    base = os.getenv("SMARTD_PUBLIC_UI_URL", "").strip().rstrip("/")
    return base or "http://localhost:3000"


def invitation_accept_url(token: str) -> str:
    return f"{_public_ui_url()}/invite/accept#token={quote(token, safe='')}"


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def invitation_public_record(invitation: OrgInvitation) -> dict[str, Any]:
    return {
        "id": invitation.id,
        "org_id": invitation.org_id,
        "email": invitation.email,
        "role": invitation.role,
        "expires_at": _iso(invitation.expires_at),
        "invited_by": invitation.invited_by,
    }


def _delivery_payload(invitation: OrgInvitation, token: str) -> dict[str, Any]:
    return {
        "org_id": invitation.org_id,
        "invitation": invitation_public_record(invitation),
        "accept_url": invitation_accept_url(token),
        "token": token,
    }


def _require_org(org_id: str) -> str:
    oid = (org_id or "").strip()
    if load_workspace().organization_by_id(oid) is None:
        raise InvitationRejected(f"Organization not found: {oid}", 404)
    return oid


def _already_member(user_id: str, org_id: str) -> bool:
    return any(grant.org_id == org_id for grant in get_user_org_grants(user_id))


def create_org_invitation(
    org_id: str,
    *,
    email: str,
    role: str,
    invited_by: str | None,
) -> dict[str, Any]:
    oid = _require_org(org_id)
    normalized_email = (email or "").strip().lower()
    if not normalized_email or "@" not in normalized_email:
        raise InvitationRejected("A valid email is required.")
    try:
        normalized_role = normalize_user_org_role_for_org(role, oid)
    except ValueError as exc:
        raise InvitationRejected(str(exc)) from exc
    existing = get_user_by_email(normalized_email)
    if existing is not None:
        if existing.is_platform_admin:
            raise InvitationRejected("Platform administrators cannot be org members.")
        if _already_member(existing.id, oid):
            raise InvitationRejected("This user is already a member of the organization.", 409)
    try:
        invitation, token = create_invitation(
            org_id=oid,
            email=normalized_email,
            role=normalized_role,
            invited_by=invited_by,
        )
    except ValueError as exc:
        raise InvitationRejected(str(exc), 409) from exc
    log.info(
        "Org invitation created org_id=%s invitation_id=%s email=%.3s*** role=%s actor=%s",
        oid,
        invitation.id,
        normalized_email,
        normalized_role,
        invited_by or "api-key",
    )
    return _delivery_payload(invitation, token)


def list_org_invitations(org_id: str) -> dict[str, Any]:
    oid = _require_org(org_id)
    return {
        "org_id": oid,
        "invitations": [invitation_public_record(item) for item in list_pending_invitations(oid)],
    }


def revoke_org_invitation(org_id: str, invitation_id: str, *, actor: str | None) -> dict[str, Any]:
    oid = _require_org(org_id)
    if not revoke_invitation(oid, invitation_id):
        raise InvitationRejected("Invitation not found.", 404)
    log.info(
        "Org invitation revoked org_id=%s invitation_id=%s actor=%s",
        oid,
        invitation_id,
        actor or "api-key",
    )
    return {"org_id": oid, "invitation_id": invitation_id, "revoked": True}


def resend_org_invitation(org_id: str, invitation_id: str, *, actor: str | None) -> dict[str, Any]:
    oid = _require_org(org_id)
    rotated = rotate_invitation_token(oid, invitation_id)
    if rotated is None:
        raise InvitationRejected("Invitation not found.", 404)
    invitation, token = rotated
    log.info(
        "Org invitation resent org_id=%s invitation_id=%s actor=%s",
        oid,
        invitation.id,
        actor or "api-key",
    )
    return _delivery_payload(invitation, token)


def _open_invitation(token: str) -> OrgInvitation:
    invitation = get_invitation_by_token(token)
    if invitation is None or not invitation_is_open(invitation):
        raise InvitationRejected(INVALID_INVITATION_DETAIL)
    return invitation


def _org_display_name(org_id: str) -> str:
    try:
        from local_rag.workspace.loader import load_workspace

        org = load_workspace().organization_by_id(org_id)
        name = str(getattr(org, "display_name", "") or "").strip()
        if name:
            return name
    except Exception:
        log.debug("Invitation org display name unavailable org_id=%s", org_id)
    return org_id


def preview_invitation(token: str) -> dict[str, Any]:
    invitation = _open_invitation(token)
    existing = get_user_by_email(invitation.email)
    force_sso = password_login_blocked_for_org(invitation.org_id)
    return {
        "org_id": invitation.org_id,
        "org_display_name": _org_display_name(invitation.org_id),
        "email": invitation.email,
        "role": invitation.role,
        "expires_at": _iso(invitation.expires_at),
        "force_sso": force_sso,
        "sso_enabled": org_sso_enabled(invitation.org_id),
        "existing_user": existing is not None,
        "password_required": existing is None and not force_sso,
    }


def _grant_invited_user(invitation: OrgInvitation, *, password: str | None, display_name: str | None):
    existing = get_user_by_email(invitation.email)
    force_sso = password_login_blocked_for_org(invitation.org_id)
    if existing is not None:
        if existing.is_platform_admin:
            raise InvitationRejected("Platform administrators cannot be org members.")
        if not existing.is_active:
            raise InvitationRejected(INVALID_INVITATION_DETAIL)
        upsert_user_org_grant(existing.id, invitation.org_id, invitation.role)
        return existing
    if force_sso:
        if (password or "").strip():
            raise InvitationRejected("This organization requires SSO. Do not set a password.")
        return create_user_without_password(
            invitation.email,
            display_name=display_name,
            org_ids=[OrgGrant(org_id=invitation.org_id, role=invitation.role)],
        )
    plain = (password or "").strip()
    if not plain:
        raise InvitationRejected("Password is required to accept this invitation.")
    try:
        return create_user(
            invitation.email,
            plain,
            display_name=display_name,
            org_ids=[OrgGrant(org_id=invitation.org_id, role=invitation.role)],
            must_change_password=False,
        )
    except ValueError as exc:
        raise InvitationRejected(str(exc)) from exc
    except Exception:
        raced = get_user_by_email(invitation.email)
        if raced is None:
            raise
        if raced.is_platform_admin or not raced.is_active:
            raise InvitationRejected(INVALID_INVITATION_DETAIL)
        upsert_user_org_grant(raced.id, invitation.org_id, invitation.role)
        return raced


def accept_invitation(
    token: str,
    *,
    password: str | None = None,
    display_name: str | None = None,
) -> dict[str, Any]:
    invitation = _open_invitation(token)
    user = _grant_invited_user(
        invitation,
        password=password,
        display_name=(display_name or "").strip() or None,
    )
    if not mark_invitation_accepted(invitation.id):
        raise InvitationRejected(INVALID_INVITATION_DETAIL)
    force_sso = password_login_blocked_for_org(invitation.org_id)
    log.info(
        "Org invitation accepted org_id=%s invitation_id=%s user_id=%s",
        invitation.org_id,
        invitation.id,
        user.id,
    )
    payload: dict[str, Any] = {
        "org_id": invitation.org_id,
        "org_display_name": _org_display_name(invitation.org_id),
        "email": invitation.email,
        "role": invitation.role,
        "force_sso": force_sso,
        "next": "sso" if force_sso else "login",
    }
    if force_sso or org_sso_enabled(invitation.org_id):
        payload["sso_authorize_path"] = f"/api/auth/sso/{invitation.org_id}/authorize"
    return payload
