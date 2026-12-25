"""Account lifecycle routes: set-password for social-only users and self-service account deletion."""

from __future__ import annotations

import re
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from api.deps.auth import AuthenticatedUser, require_authenticated_user
from api.deps.client_ip import resolve_client_ip
from api.middleware.auth_rate_limit import login_rate_limit_status
from api.routes.auth import _ensure_identity_ready
from api.services.auth_cookies import clear_refresh_token_cookie
from api.services.auth_email_service import (
    EmailDeliveryError,
    is_smtp_configured,
    send_account_delete_otp_email,
)
from api.services.auth_security_alerts import (
    send_account_deleted_alert_email,
    send_password_changed_alert_email,
)
from local_rag.db.auth_email_code_store import (
    OTP_RESEND_COOLDOWN_SECONDS,
    OTP_TTL_MINUTES,
    PURPOSE_ACCOUNT_DELETE,
    create_email_code,
    invalidate_active_codes,
    seconds_until_resend_allowed,
    verify_and_consume_email_code,
)
from local_rag.db.passkey_store import delete_all_user_passkeys
from local_rag.db.postgres import ensure_schema, get_postgres_connection
from local_rag.logger import log
from local_rag.security.api_key_cache import invalidate_api_key_cache
from local_rag.security.password import verify_password_or_dummy
from local_rag.security.user_store import (
    User,
    bump_token_version,
    change_user_password,
    get_user_by_id,
    get_user_org_grants,
    list_org_members,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

_OTP_RE = re.compile(r"^\d{6}$")
_ADMIN_ROLES = frozenset({"owner", "admin", "org_admin"})


class SetPasswordRequest(BaseModel):
    new_password: str = Field(..., min_length=1, max_length=256)


class DeleteAccountRequest(BaseModel):
    confirm_phrase: str = Field(..., min_length=1, max_length=32)
    current_password: str | None = Field(default=None, max_length=256)
    otp_code: str | None = Field(default=None, max_length=12)


def _check_rate_limit(request: Request, *, scope: str, key: str = "") -> None:
    from local_rag.security.rate_limit.service import LoginRateLimitStatus

    status = login_rate_limit_status(client_ip=resolve_client_ip(request), email=f"{scope}:{key}")
    if status == LoginRateLimitStatus.LIMITED:
        raise HTTPException(status_code=429, detail="Too many attempts. Wait a minute and try again.")
    if status == LoginRateLimitStatus.UNAVAILABLE:
        raise HTTPException(status_code=503, detail="Rate limiting service unavailable. Try again shortly.")


def _org_display_name(org_id: str) -> str:
    try:
        from local_rag.db.organization_store import get_organization

        org = get_organization(org_id)
        if org and getattr(org, "display_name", None):
            return str(org.display_name)
    except Exception:
        pass
    return org_id


def _enforce_sole_owner_guard(user: User) -> list[str]:
    """Ensure user is not the sole owner/admin of a shared org with other active members.

    Returns list of single-member org_ids owned exclusively by this user (safe to deactivate).
    """
    grants = get_user_org_grants(user.id)
    solo_org_ids: list[str] = []
    for grant in grants:
        members = list_org_members(grant.org_id)
        other_active_members = [
            m
            for m in members
            if str(m.get("user_id") or "") != user.id and m.get("is_active", True)
        ]
        if not other_active_members:
            solo_org_ids.append(grant.org_id)
            continue
        if (grant.role or "").strip().lower() in _ADMIN_ROLES:
            other_admins = [
                m
                for m in other_active_members
                if str(m.get("role") or "").strip().lower() in _ADMIN_ROLES
            ]
            if not other_admins:
                org_name = _org_display_name(grant.org_id)
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Transfer ownership or remove other members from {org_name} "
                        "before deleting your account."
                    ),
                )
    return solo_org_ids


def _anonymize_and_deactivate_user(user: User, solo_org_ids: list[str]) -> None:
    """Revoke all sessions/credentials, remove social links & passkeys, and anonymize user."""
    delete_all_user_passkeys(user.id)
    anonymized_email = f"deleted-{user.id}@deleted.invalid"
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute("DELETE FROM user_social_identities WHERE user_id = %s", (user.id,))
        conn.execute("DELETE FROM user_identities WHERE user_id = %s", (user.id,))
        conn.execute("DELETE FROM user_mfa_recovery_codes WHERE user_id = %s", (user.id,))
        conn.execute(
            "DELETE FROM auth_email_codes WHERE user_id = %s OR lower(email) = lower(%s)",
            (user.id, user.email),
        )
        conn.execute("DELETE FROM user_mfa_totp WHERE user_id = %s", (user.id,))
        conn.execute("DELETE FROM user_org_grants WHERE user_id = %s", (user.id,))
        conn.execute(
            """
            UPDATE refresh_tokens
            SET revoked_at = now()
            WHERE user_id = %s AND revoked_at IS NULL
            """,
            (user.id,),
        )
        conn.execute(
            """
            UPDATE api_keys
            SET revoked_at = now()
            WHERE user_id = %s::uuid AND revoked_at IS NULL
            """,
            (user.id,),
        )
        for org_id in solo_org_ids:
            conn.execute(
                """
                UPDATE organizations
                SET is_active = false
                WHERE id = %s
                """,
                (org_id,),
            )
        conn.execute(
            """
            UPDATE users
            SET email = %s,
                display_name = 'Deleted User',
                password_hash = NULL,
                password_login_enabled = false,
                is_active = false,
                deleted_at = now()
            WHERE id = %s
            """,
            (anonymized_email, user.id),
        )
        conn.commit()
    invalidate_api_key_cache()
    bump_token_version(user.id)


@router.post("/password/set")
def set_local_password(
    body: SetPasswordRequest,
    request: Request,
    auth: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, Any]:
    """Allow social-only or passkey-only users without a local password to set one."""
    from local_rag.db.audit import audit_auth_event

    _ensure_identity_ready()
    user = get_user_by_id(auth.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is inactive.")
    if user.password_login_enabled and user.password_hash:
        raise HTTPException(
            status_code=400,
            detail="Your account already has a password. Use change password instead.",
        )

    try:
        change_user_password(user.id, body.new_password, enable_password_login=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    ip = resolve_client_ip(request)
    audit_auth_event(action="password_set", user_id=user.id, actor_ip=ip)
    send_password_changed_alert_email(
        to_email=user.email,
        display_name=user.display_name,
        reason="set",
        ip_address=ip,
    )
    log.info("[auth] Local password set for passwordless user_id=%s", user.id)
    return {
        "status": "password_set",
        "message": "Your local password has been set. You can now sign in with email and password.",
    }


@router.post("/account/delete/request-otp")
def request_account_delete_otp(
    request: Request,
    auth: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, Any]:
    """Send a fresh 6-digit email OTP to confirm self-service deletion for passwordless users."""
    _ensure_identity_ready()
    user = get_user_by_id(auth.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is inactive.")
    _check_rate_limit(request, scope="account_delete_otp", key=user.id)

    if not is_smtp_configured():
        raise HTTPException(
            status_code=503,
            detail="Email confirmation is not configured on this server. Set a local password first to delete your account.",
        )

    wait = seconds_until_resend_allowed(user.email, PURPOSE_ACCOUNT_DELETE)
    if wait > 0:
        raise HTTPException(
            status_code=429,
            detail=f"Please wait {wait} seconds before requesting another confirmation code.",
            headers={"Retry-After": str(wait)},
        )

    code, _record = create_email_code(
        email=user.email,
        purpose=PURPOSE_ACCOUNT_DELETE,
        user_id=user.id,
        ttl_minutes=OTP_TTL_MINUTES,
    )
    try:
        send_account_delete_otp_email(
            to_email=user.email,
            code=code,
            display_name=user.display_name,
        )
    except EmailDeliveryError as exc:
        invalidate_active_codes(user.email, PURPOSE_ACCOUNT_DELETE)
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return {
        "status": "otp_sent",
        "email": user.email,
        "expires_in_minutes": OTP_TTL_MINUTES,
        "resend_cooldown_seconds": OTP_RESEND_COOLDOWN_SECONDS,
    }


def _execute_account_deletion(
    body: DeleteAccountRequest,
    request: Request,
    response: Response,
    auth: AuthenticatedUser,
) -> dict[str, Any]:
    from local_rag.db.audit import audit_auth_event

    _ensure_identity_ready()
    user = get_user_by_id(auth.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is inactive.")
    _check_rate_limit(request, scope="account_delete", key=user.id)

    if body.confirm_phrase.strip() != "DELETE":
        raise HTTPException(
            status_code=400,
            detail='Type "DELETE" exactly to confirm permanent account deletion.',
        )

    has_password = bool(user.password_login_enabled and user.password_hash)
    if has_password:
        if not body.current_password or not verify_password_or_dummy(body.current_password, user.password_hash):
            raise HTTPException(status_code=401, detail="Current password is incorrect.")
    else:
        cleaned_code = (body.otp_code or "").strip()
        if not _OTP_RE.match(cleaned_code):
            raise HTTPException(
                status_code=400,
                detail="Enter the 6-digit confirmation code sent to your email.",
            )
        result = verify_and_consume_email_code(
            email=user.email,
            purpose=PURPOSE_ACCOUNT_DELETE,
            code=cleaned_code,
        )
        if not result.ok or result.record is None:
            raise HTTPException(status_code=401, detail="Invalid or expired confirmation code.")

    solo_org_ids = _enforce_sole_owner_guard(user)
    original_email = user.email
    if solo_org_ids:
        from api.services.account_deletion import purge_solo_org_data

        purge_summary = purge_solo_org_data(solo_org_ids)
        if purge_summary["errors"]:
            log.error("[auth] Account deletion aborted: solo-org purge errors=%s", purge_summary["errors"])
            raise HTTPException(
                status_code=503,
                detail="Could not purge organization data right now. Your account was not deleted; try again shortly.",
            )
    original_display_name = user.display_name
    actor_ip = resolve_client_ip(request)

    _anonymize_and_deactivate_user(user, solo_org_ids)
    audit_auth_event(action="account_deleted", user_id=user.id, actor_ip=actor_ip)
    send_account_deleted_alert_email(
        to_email=original_email,
        display_name=original_display_name,
    )
    clear_refresh_token_cookie(response, request=request)
    log.info("[auth] Account permanently deleted user_id=%s", user.id)
    return {
        "status": "deleted",
        "message": "Your account has been permanently deleted.",
    }


@router.delete("/account", operation_id="delete_own_account")
def delete_own_account(
    request: Request,
    response: Response,
    auth: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
    body: DeleteAccountRequest = Body(...),
) -> dict[str, Any]:
    return _execute_account_deletion(body, request, response, auth)


@router.post("/account/delete", operation_id="post_delete_own_account")
def post_delete_own_account(
    body: DeleteAccountRequest,
    request: Request,
    response: Response,
    auth: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, Any]:
    return _execute_account_deletion(body, request, response, auth)
