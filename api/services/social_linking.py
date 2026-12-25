"""Social account linking, unverified-email OTP fallback, and linked-provider management."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, Request

from api.errors import ErrorCode, problem_detail
from api.middleware.auth_rate_limit import login_rate_limit_status
from api.routes.auth import _client_ip
from api.services.auth_email_service import (
    EmailDeliveryError,
    is_smtp_configured,
    send_social_email_otp_email,
)
from api.services.login_mfa import require_login_mfa
from api.services.social_login import SocialLoginError, resolve_social_user
from local_rag.db.auth_email_code_store import (
    OTP_RESEND_COOLDOWN_SECONDS,
    OTP_TTL_MINUTES,
    PURPOSE_SOCIAL_EMAIL_VERIFY,
    create_email_code,
    invalidate_active_codes,
    seconds_until_resend_allowed,
    verify_and_consume_email_code,
)
from local_rag.db.org_invitation_store import (
    get_invitation_by_id,
    invitation_is_open,
    mark_invitation_accepted,
)
from local_rag.db.social_login_store import (
    link_social_identity,
    list_user_social_identities,
    unlink_social_identity,
    user_has_social_provider,
)
from local_rag.db.social_pending_store import (
    KIND_LINK_EXISTING,
    KIND_VERIFY_EMAIL,
    SocialPendingAction,
    consume_social_pending_action,
    create_social_pending_action,
    get_social_pending_action,
)
from local_rag.logger import log
from local_rag.security.password import verify_password_or_dummy
from local_rag.security.rate_limit.service import LoginRateLimitStatus
from local_rag.security.social_oidc import create_social_exchange_token
from local_rag.security.social_providers import SOCIAL_PROVIDERS
from local_rag.security.sso_policy import org_force_sso
from local_rag.security.user_store import (
    User,
    get_user_by_email,
    get_user_by_id,
    get_user_org_grants,
    upsert_user_org_grant,
)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_OTP_RE = re.compile(r"^\d{6}$")

_PROVIDER_LABELS = {
    "google": "Google",
    "microsoft": "Microsoft",
    "github": "GitHub",
    "apple": "Apple",
}


def provider_label(provider: str) -> str:
    return _PROVIDER_LABELS.get((provider or "").strip().lower(), provider.title())


def _check_rate_limit(request: Request, *, scope: str, key: str) -> None:
    ip = _client_ip(request)
    status = login_rate_limit_status(client_ip=ip, email=f"{scope}:{key}")
    if status == LoginRateLimitStatus.UNAVAILABLE:
        raise HTTPException(
            status_code=503,
            detail="Authentication rate limiter is temporarily unavailable. Try again shortly.",
        )
    if status == LoginRateLimitStatus.LIMITED:
        raise HTTPException(
            status_code=429,
            detail="Too many attempts. Please wait a minute and try again.",
            headers={"Retry-After": "60"},
        )


def _reject_force_sso(user: User) -> None:
    if user.is_platform_admin:
        return
    for grant in get_user_org_grants(user.id):
        if org_force_sso(grant.org_id):
            raise HTTPException(
                status_code=403,
                detail="Your organization requires Single Sign-On. Social sign-in cannot be linked.",
            )


def _seconds_remaining(expires_at: datetime) -> int:
    delta = (expires_at - datetime.now(UTC)).total_seconds()
    return max(0, int(delta))


def start_pending_link(
    *,
    provider: str,
    subject: str,
    email: str,
    display_name: str,
    target_user_id: str,
    invite_id: str | None = None,
    return_to: str | None = None,
) -> str:
    return create_social_pending_action(
        kind=KIND_LINK_EXISTING,
        provider=provider,
        subject=subject,
        email=email,
        display_name=display_name,
        target_user_id=target_user_id,
        invite_id=invite_id,
        return_to=return_to,
    )


def preview_pending_link(token: str) -> dict[str, Any]:
    action = get_social_pending_action(token, kind=KIND_LINK_EXISTING)
    if action is None:
        raise HTTPException(
            status_code=400,
            detail="This link session has expired or was already used. Start social sign-in again.",
        )
    return {
        "provider": action.provider,
        "provider_label": provider_label(action.provider),
        "email": action.email or "",
        "display_name": action.display_name,
        "expires_in_seconds": _seconds_remaining(action.expires_at),
    }


def confirm_social_link(
    *,
    token: str,
    password: str,
    mfa_code: str | None,
    request: Request,
) -> tuple[User, str | None]:
    action = get_social_pending_action(token, kind=KIND_LINK_EXISTING)
    if action is None or not action.target_user_id:
        raise HTTPException(
            status_code=400,
            detail="This link session has expired or was already used. Start social sign-in again.",
        )
    user = get_user_by_id(action.target_user_id)
    if user is None or not user.is_active or not user.password_login_enabled or not user.password_hash:
        raise HTTPException(
            status_code=401,
            detail=problem_detail(code=ErrorCode.INVALID_CREDENTIALS, detail="Invalid credentials."),
        )
    _check_rate_limit(request, scope="social_link", key=user.email)
    _reject_force_sso(user)

    if not verify_password_or_dummy(password, user.password_hash):
        raise HTTPException(
            status_code=401,
            detail=problem_detail(code=ErrorCode.INVALID_CREDENTIALS, detail="Invalid credentials."),
        )

    require_login_mfa(user, mfa_code)

    consumed = consume_social_pending_action(token, kind=KIND_LINK_EXISTING)
    if consumed is None:
        raise HTTPException(
            status_code=400,
            detail="This link session has expired or was already used. Start social sign-in again.",
        )

    if not user_has_social_provider(user.id, consumed.provider):
        link_social_identity(
            provider=consumed.provider,
            subject=consumed.subject,
            user_id=user.id,
            email=consumed.email or user.email,
        )

    if consumed.invite_id and not user.is_platform_admin:
        invitation = get_invitation_by_id(consumed.invite_id)
        if (
            invitation is not None
            and invitation_is_open(invitation)
            and invitation.email.strip().lower() == user.email.strip().lower()
            and not org_force_sso(invitation.org_id)
        ):
            upsert_user_org_grant(user.id, invitation.org_id, invitation.role)
            mark_invitation_accepted(invitation.id)

    log.info("Social account linked user_id=%s provider=%s", user.id, consumed.provider)
    return user, consumed.return_to


def start_pending_email_verify(
    *,
    provider: str,
    subject: str,
    suggested_email: str,
    display_name: str,
    invite_id: str | None = None,
    return_to: str | None = None,
    intent: str = "login",
    terms_version: str | None = None,
) -> str:
    return create_social_pending_action(
        kind=KIND_VERIFY_EMAIL,
        provider=provider,
        subject=subject,
        email=suggested_email or None,
        display_name=display_name,
        invite_id=invite_id,
        return_to=return_to,
        intent=intent,
        terms_version=terms_version,
    )


def preview_pending_email_verify(token: str) -> dict[str, Any]:
    action = get_social_pending_action(token, kind=KIND_VERIFY_EMAIL)
    if action is None:
        raise HTTPException(
            status_code=400,
            detail="This verification session has expired or was already used. Start social sign-in again.",
        )
    return {
        "provider": action.provider,
        "provider_label": provider_label(action.provider),
        "suggested_email": action.email or "",
        "display_name": action.display_name,
        "intent": action.intent,
        "expires_in_seconds": _seconds_remaining(action.expires_at),
    }


def _normalize_email(raw: str) -> str:
    cleaned = (raw or "").strip().lower()
    if not _EMAIL_RE.match(cleaned):
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    return cleaned


def send_social_email_otp(*, token: str, email: str, request: Request) -> dict[str, Any]:
    action = get_social_pending_action(token, kind=KIND_VERIFY_EMAIL)
    if action is None:
        raise HTTPException(
            status_code=400,
            detail="This verification session has expired or was already used. Start social sign-in again.",
        )
    normalized = _normalize_email(email)
    _check_rate_limit(request, scope="social_email_otp", key=normalized)

    if not is_smtp_configured():
        raise HTTPException(
            status_code=503,
            detail="Email verification is not available on this server right now. Sign in with email and password instead.",
        )

    wait = seconds_until_resend_allowed(normalized, PURPOSE_SOCIAL_EMAIL_VERIFY)
    if wait > 0:
        raise HTTPException(
            status_code=429,
            detail=f"Please wait {wait} seconds before requesting another verification code.",
            headers={"Retry-After": str(wait)},
        )

    code, _record = create_email_code(
        email=normalized,
        purpose=PURPOSE_SOCIAL_EMAIL_VERIFY,
        payload={"provider": action.provider, "subject": action.subject},
    )
    try:
        send_social_email_otp_email(
            to_email=normalized,
            code=code,
            provider_label=provider_label(action.provider),
            display_name=action.display_name or None,
        )
    except EmailDeliveryError as exc:
        invalidate_active_codes(normalized, PURPOSE_SOCIAL_EMAIL_VERIFY)
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return {
        "status": "verification_required",
        "email": normalized,
        "expires_in_minutes": OTP_TTL_MINUTES,
        "resend_cooldown_seconds": OTP_RESEND_COOLDOWN_SECONDS,
    }


def _otp_error_detail(reason: str, attempts_remaining: int) -> str:
    if reason == "expired":
        return "This verification code has expired. Request a new code."
    if reason == "locked":
        return "Too many incorrect attempts. Request a new verification code."
    if reason == "mismatch" and attempts_remaining > 0:
        return f"Incorrect verification code. {attempts_remaining} attempt(s) remaining."
    return "Invalid or expired verification code."


def confirm_social_email_otp(
    *,
    token: str,
    email: str,
    code: str,
    request: Request,
) -> dict[str, Any]:
    action = get_social_pending_action(token, kind=KIND_VERIFY_EMAIL)
    if action is None:
        raise HTTPException(
            status_code=400,
            detail="This verification session has expired or was already used. Start social sign-in again.",
        )
    normalized = _normalize_email(email)
    _check_rate_limit(request, scope="social_email_verify", key=normalized)

    cleaned_code = (code or "").strip()
    if not _OTP_RE.match(cleaned_code):
        raise HTTPException(status_code=400, detail="Enter the 6-digit verification code.")

    result = verify_and_consume_email_code(
        email=normalized,
        purpose=PURPOSE_SOCIAL_EMAIL_VERIFY,
        code=cleaned_code,
    )
    if not result.ok or result.record is None:
        raise HTTPException(
            status_code=400,
            detail=_otp_error_detail(result.reason, result.attempts_remaining),
        )
    payload = result.record.payload or {}
    if payload.get("provider") != action.provider or payload.get("subject") != action.subject:
        raise HTTPException(status_code=400, detail="Invalid or expired verification code.")

    consumed = consume_social_pending_action(token, kind=KIND_VERIFY_EMAIL)
    if consumed is None:
        raise HTTPException(
            status_code=400,
            detail="This verification session has expired or was already used. Start social sign-in again.",
        )

    try:
        user = resolve_social_user(
            provider=consumed.provider,
            subject=consumed.subject,
            email=normalized,
            email_verified=True,
            display_name=consumed.display_name,
            invitation_id=consumed.invite_id,
            intent=consumed.intent,
            terms_version=consumed.terms_version,
        )
    except SocialLoginError as exc:
        if exc.code == "account_exists":
            existing = get_user_by_email(normalized)
            if existing is not None and existing.is_active and existing.password_login_enabled:
                link_token = start_pending_link(
                    provider=consumed.provider,
                    subject=consumed.subject,
                    email=normalized,
                    display_name=consumed.display_name,
                    target_user_id=existing.id,
                    invite_id=consumed.invite_id,
                    return_to=consumed.return_to,
                )
                return {
                    "status": "link_required",
                    "link_token": link_token,
                    "provider": consumed.provider,
                    "email": normalized,
                }
            raise HTTPException(
                status_code=409,
                detail="An account already uses this email. Sign in with that account instead.",
            ) from exc
        if exc.code == "account_not_found":
            raise HTTPException(
                status_code=404,
                detail="No account exists for this email yet. Create an account first to sign in.",
            ) from exc
        if exc.code == "signup_disabled":
            raise HTTPException(
                status_code=403,
                detail="Self-service account creation is turned off on this server.",
            ) from exc
        if exc.code == "force_sso":
            raise HTTPException(
                status_code=403,
                detail="Your organization requires Single Sign-On. Open the sign-in link from your organization.",
            ) from exc
        raise HTTPException(status_code=400, detail="Could not complete social sign-in.") from exc

    exchange = create_social_exchange_token(user_id=user.id)
    return {
        "status": "exchange_required",
        "exchange_token": exchange,
        "return_to": consumed.return_to,
    }


def list_linked_providers(user: User) -> dict[str, Any]:
    identities = list_user_social_identities(user.id)
    has_pw = bool(user.password_login_enabled and user.password_hash)
    return {
        "password_login_enabled": has_pw,
        "has_password": has_pw,
        "providers": [
            {
                "provider": item.provider,
                "label": provider_label(item.provider),
                "email": item.email,
                "linked_at": item.created_at.isoformat() if item.created_at else None,
            }
            for item in identities
        ],
    }


def unlink_provider(user: User, provider: str) -> dict[str, Any]:
    cleaned = (provider or "").strip().lower()
    if cleaned not in SOCIAL_PROVIDERS:
        raise HTTPException(status_code=404, detail="Unknown social provider.")
    identities = list_user_social_identities(user.id)
    matching = [item for item in identities if item.provider == cleaned]
    if not matching:
        raise HTTPException(status_code=404, detail=f"{provider_label(cleaned)} is not linked to your account.")
    from local_rag.db.passkey_store import count_user_passkeys
    from local_rag.db.postgres import is_postgres_store_enabled

    has_pw = bool(user.password_login_enabled and user.password_hash)
    passkey_count = count_user_passkeys(user.id) if is_postgres_store_enabled() else 0
    if not has_pw and len(identities) <= 1 and passkey_count == 0:
        raise HTTPException(
            status_code=400,
            detail="Add a password, passkey, or another sign-in method before disconnecting this account.",
        )
    unlink_social_identity(user_id=user.id, provider=cleaned)
    log.info("Social provider unlinked user_id=%s provider=%s", user.id, cleaned)
    return {"unlinked": cleaned}
