"""Create, accept, revoke, and resend organization invitations."""

from __future__ import annotations

from local_rag.branding import app_display_name

import csv
import io
import os
import smtplib
from datetime import UTC, datetime
from email.message import EmailMessage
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
    get_user_by_id,
    get_user_org_grants,
    upsert_user_org_grant,
)
from local_rag.workspace.loader import load_workspace

INVALID_INVITATION_DETAIL = "Invitation is invalid or expired."


class InvitationRejected(Exception):
    def __init__(
        self,
        detail: str,
        status_code: int = 400,
        *,
        code: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code
        self.code = code
        self.extra = dict(extra) if extra else {}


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


INVITATION_SHARE_NOTICE = (
    "Treat this invitation link as a secret credential and share it directly with the invitee."
)


def _try_send_invitation_email(
    *,
    to_email: str,
    accept_url: str,
    org_display_name: str,
    role: str,
) -> bool:
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    if not smtp_host:
        return False
    smtp_port = int(os.getenv("SMTP_PORT", "587").strip() or "587")
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "").strip()
    from_addr = os.getenv("SMTP_FROM", smtp_user or "noreply@ragstudio.local").strip()
    msg = EmailMessage()
    msg["Subject"] = f"You're invited to join {org_display_name} on {app_display_name()}"
    msg["From"] = from_addr
    msg["To"] = to_email
    msg.set_content(
        f"You have been invited to join {org_display_name} as {role}.\n\n"
        f"Accept your invitation here:\n{accept_url}\n\n"
        "This link expires in 7 days and can only be used once."
    )
    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as client:
            if os.getenv("SMTP_STARTTLS", "1").strip().lower() in {"1", "true", "yes"}:
                client.starttls()
            if smtp_user and smtp_password:
                client.login(smtp_user, smtp_password)
            client.send_message(msg)
        return True
    except Exception as exc:
        log.warning("Invitation email delivery failed to=%s err=%s", to_email, exc)
        return False


def _delivery_payload(invitation: OrgInvitation, token: str) -> dict[str, Any]:
    accept_url = invitation_accept_url(token)
    email_sent = _try_send_invitation_email(
        to_email=invitation.email,
        accept_url=accept_url,
        org_display_name=_org_display_name(invitation.org_id),
        role=invitation.role,
    )
    return {
        "org_id": invitation.org_id,
        "invitation": invitation_public_record(invitation),
        "accept_url": accept_url,
        "token": token,
        "email_sent": email_sent,
        "share_notice": INVITATION_SHARE_NOTICE,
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
        "requires_signin": existing is not None,
        "password_required": existing is None and not force_sso,
    }


def _check_signed_in_email_match(
    invitation: OrgInvitation,
    authenticated_user_id: str | None,
) -> None:
    if not authenticated_user_id:
        return
    auth_user = get_user_by_id(authenticated_user_id)
    if auth_user is None:
        return
    if auth_user.email.strip().lower() != invitation.email.strip().lower():
        raise InvitationRejected(
            f"You are signed in as {auth_user.email}, but this invitation is for {invitation.email}. "
            "Sign out and switch accounts to accept it.",
            403,
            code="email_mismatch",
            extra={
                "expected_email": invitation.email,
                "signed_in_email": auth_user.email,
            },
        )


def _verify_existing_account_owner(
    existing: Any,
    *,
    authenticated_user_id: str | None,
) -> None:
    """Require an authenticated session (with MFA already satisfied) for existing accounts."""
    if authenticated_user_id and authenticated_user_id == existing.id:
        return
    raise InvitationRejected(
        "An account with this email already exists. Sign in as that account to accept this invitation.",
        401,
        code="signin_required",
        extra={"expected_email": existing.email},
    )


def _grant_invited_user(
    invitation: OrgInvitation,
    *,
    password: str | None,
    display_name: str | None,
    authenticated_user_id: str | None = None,
) -> tuple[Any, bool]:
    _check_signed_in_email_match(invitation, authenticated_user_id)
    existing = get_user_by_email(invitation.email)
    force_sso = password_login_blocked_for_org(invitation.org_id)
    if existing is not None:
        if existing.is_platform_admin:
            raise InvitationRejected("Platform administrators cannot be org members.")
        if not existing.is_active:
            raise InvitationRejected(INVALID_INVITATION_DETAIL)
        _verify_existing_account_owner(
            existing,
            authenticated_user_id=authenticated_user_id,
        )
        upsert_user_org_grant(existing.id, invitation.org_id, invitation.role)
        return existing, False
    if force_sso:
        if (password or "").strip():
            raise InvitationRejected("This organization requires SSO. Do not set a password.")
        created_sso = create_user_without_password(
            invitation.email,
            display_name=display_name,
            org_ids=[OrgGrant(org_id=invitation.org_id, role=invitation.role)],
        )
        return created_sso, False
    plain = (password or "").strip()
    if not plain:
        raise InvitationRejected("Password is required to accept this invitation.")
    try:
        created = create_user(
            invitation.email,
            plain,
            display_name=display_name,
            org_ids=[OrgGrant(org_id=invitation.org_id, role=invitation.role)],
            must_change_password=False,
        )
        return created, True
    except ValueError as exc:
        raise InvitationRejected(str(exc)) from exc
    except Exception:
        raced = get_user_by_email(invitation.email)
        if raced is None:
            raise
        if raced.is_platform_admin or not raced.is_active:
            raise InvitationRejected(INVALID_INVITATION_DETAIL)
        _verify_existing_account_owner(raced, authenticated_user_id=authenticated_user_id)
        upsert_user_org_grant(raced.id, invitation.org_id, invitation.role)
        return raced, False


def _issue_invite_tokens(user: Any, *, org_id: str) -> dict[str, Any] | None:
    from api.routes.auth import _issue_token_pair
    from local_rag.security.jwt_auth import is_jwt_configured

    if not is_jwt_configured():
        return None
    try:
        tokens = _issue_token_pair(user, explicit_org_id=org_id)
        return tokens.model_dump()
    except Exception as exc:
        log.warning("Could not issue auto sign-in tokens after invite accept user_id=%s err=%s", user.id, exc)
        return None


def accept_invitation(
    token: str,
    *,
    password: str | None = None,
    display_name: str | None = None,
    authenticated_user_id: str | None = None,
) -> dict[str, Any]:
    invitation = _open_invitation(token)
    user, created_new_password_user = _grant_invited_user(
        invitation,
        password=password,
        display_name=(display_name or "").strip() or None,
        authenticated_user_id=authenticated_user_id,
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
    token_payload = (
        _issue_invite_tokens(user, org_id=invitation.org_id)
        if created_new_password_user and not force_sso
        else None
    )
    already_signed_in = bool(authenticated_user_id and authenticated_user_id == user.id)
    if force_sso:
        next_step = "sso"
    elif token_payload is not None or already_signed_in:
        next_step = "app"
    else:
        next_step = "login"
    payload: dict[str, Any] = {
        "org_id": invitation.org_id,
        "org_display_name": _org_display_name(invitation.org_id),
        "email": invitation.email,
        "role": invitation.role,
        "force_sso": force_sso,
        "next": next_step,
    }
    if token_payload is not None:
        payload["status"] = "authenticated"
        payload.update(token_payload)
    if force_sso or org_sso_enabled(invitation.org_id):
        payload["sso_authorize_path"] = f"/api/auth/sso/{invitation.org_id}/authorize"
    return payload


MAX_BULK_INVITE_ROWS = 200


def bulk_create_org_invitations(
    org_id: str,
    *,
    csv_text: str,
    invited_by: str | None,
    default_role: str = "member",
    role_guard: Any | None = None,
) -> dict[str, Any]:
    """Parse a CSV of email[,role] rows and return per-row outcomes."""
    oid = _require_org(org_id)
    reader = csv.reader(io.StringIO((csv_text or "").strip()))
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        raise InvitationRejected("CSV contains no invitation rows.", 400)
    if len(rows) > MAX_BULK_INVITE_ROWS:
        raise InvitationRejected(f"Bulk invitations are limited to {MAX_BULK_INVITE_ROWS} rows per upload.", 400)

    first_cell = rows[0][0].strip().lower()
    if first_cell in {"email", "email_address", "user_email"}:
        rows = rows[1:]

    seen_emails: set[str] = set()
    results: list[dict[str, Any]] = []
    created_count = 0
    failed_count = 0

    for idx, row in enumerate(rows, start=1):
        raw_email = (row[0] if len(row) > 0 else "").strip().lower()
        raw_role = (row[1] if len(row) > 1 and row[1].strip() else default_role).strip()
        if not raw_email or "@" not in raw_email or "." not in raw_email.split("@", 1)[-1]:
            failed_count += 1
            results.append({"row": idx, "email": raw_email, "status": "invalid", "detail": "Invalid email address."})
            continue
        if raw_email in seen_emails:
            failed_count += 1
            results.append({"row": idx, "email": raw_email, "status": "duplicate", "detail": "Duplicate email in CSV."})
            continue
        seen_emails.add(raw_email)
        if role_guard is not None:
            role_guard(raw_role)
        try:
            payload = create_org_invitation(
                oid,
                email=raw_email,
                role=raw_role,
                invited_by=invited_by,
            )
            created_count += 1
            results.append(
                {
                    "row": idx,
                    "email": raw_email,
                    "role": payload["invitation"]["role"],
                    "status": "invited",
                    "invitation_id": payload["invitation"]["id"],
                    "accept_url": payload["accept_url"],
                    "email_sent": payload["email_sent"],
                }
            )
        except InvitationRejected as exc:
            failed_count += 1
            status = "duplicate" if exc.status_code == 409 else "invalid"
            results.append({"row": idx, "email": raw_email, "status": status, "detail": exc.detail})

    return {
        "org_id": oid,
        "total": len(results),
        "created": created_count,
        "failed": failed_count,
        "results": results,
    }
