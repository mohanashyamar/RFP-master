"""Passwordless 6-digit email OTP sign-in routes under /api/auth/otp.

Security invariants:
- NEVER creates a new user account on OTP request or verify.
- Anti-enumeration: POST /api/auth/otp/request always returns an identical
  200 OK response regardless of whether an active account exists.
- Respects rate limits, Cloudflare Turnstile, org force_sso, and enrolled MFA.
"""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from api.deps.client_ip import resolve_client_ip
from api.middleware.auth_rate_limit import login_rate_limit_status
from api.routes.auth import TokenResponse, _ensure_identity_ready, _issue_token_pair
from api.services.auth_email_service import (
    EmailDeliveryError,
    is_smtp_configured,
    send_email_otp_login_code,
)
from api.services.login_mfa import require_login_mfa
from local_rag.db.auth_email_code_store import (
    OTP_TTL_MINUTES,
    PURPOSE_OTP_LOGIN,
    create_email_code,
    invalidate_active_codes,
    seconds_until_resend_allowed,
    verify_and_consume_email_code,
)
from local_rag.logger import log
from local_rag.security.sso_policy import password_login_blocked_for_org
from local_rag.security.turnstile import require_turnstile_verification
from local_rag.security.user_store import User, get_user_by_email, get_user_by_id, get_user_org_grants

router = APIRouter(prefix="/api/auth/otp", tags=["auth"])

_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_OTP_RE = re.compile(r"^\d{6}$")

UNIFORM_OTP_REQUEST_MESSAGE = (
    "If an active account exists for this email, a 6-digit sign-in code has been sent."
)


class OtpSignInRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    cf_turnstile_token: str | None = Field(default=None, max_length=4096)


class OtpSignInVerifyRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    code: str = Field(..., min_length=6, max_length=12)
    mfa_code: str | None = Field(default=None, max_length=32)


def _normalize_email(email: str) -> str:
    cleaned = (email or "").strip().lower()
    if not _EMAIL_RE.match(cleaned):
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    return cleaned


def _check_rate_limit(request: Request, *, scope: str, key: str = "") -> None:
    from local_rag.security.rate_limit.service import LoginRateLimitStatus

    status = login_rate_limit_status(client_ip=resolve_client_ip(request), email=f"{scope}:{key}")
    if status == LoginRateLimitStatus.LIMITED:
        raise HTTPException(status_code=429, detail="Too many attempts. Wait a minute and try again.")
    if status == LoginRateLimitStatus.UNAVAILABLE:
        raise HTTPException(status_code=503, detail="Rate limiting service unavailable. Try again shortly.")


def _user_is_all_force_sso(user: User) -> bool:
    if user.is_platform_admin:
        return False
    grants = get_user_org_grants(user.id)
    if not grants:
        return False
    return all(password_login_blocked_for_org(grant.org_id) for grant in grants)


def _otp_error_detail(reason: str, attempts_remaining: int) -> str:
    if reason == "expired":
        return "This sign-in code has expired. Request a new code."
    if reason == "locked":
        return "Too many incorrect attempts. Request a new sign-in code."
    if reason == "mismatch" and attempts_remaining > 0:
        return f"Incorrect sign-in code. {attempts_remaining} attempt(s) remaining."
    return "Invalid or expired sign-in code."


@router.post("/request")
def request_email_otp_signin(body: OtpSignInRequest, request: Request) -> dict[str, Any]:
    """Send a 6-digit passwordless sign-in code if an active non-force-SSO account exists."""
    _ensure_identity_ready()
    email = _normalize_email(body.email)
    require_turnstile_verification(body.cf_turnstile_token, request=request)
    _check_rate_limit(request, scope="otp_request", key=email)

    if not is_smtp_configured():
        return {"status": "ok", "message": UNIFORM_OTP_REQUEST_MESSAGE}

    user = get_user_by_email(email)
    if user is None or not user.is_active or _user_is_all_force_sso(user):
        return {"status": "ok", "message": UNIFORM_OTP_REQUEST_MESSAGE}

    wait = seconds_until_resend_allowed(email, PURPOSE_OTP_LOGIN)
    if wait > 0:
        return {"status": "ok", "message": UNIFORM_OTP_REQUEST_MESSAGE}

    code, _record = create_email_code(
        email=email,
        purpose=PURPOSE_OTP_LOGIN,
        user_id=user.id,
        ttl_minutes=OTP_TTL_MINUTES,
    )
    try:
        send_email_otp_login_code(
            to_email=email,
            code=code,
            display_name=user.display_name,
        )
    except EmailDeliveryError as exc:
        invalidate_active_codes(email, PURPOSE_OTP_LOGIN)
        log.warning("[auth-otp] Email delivery failed for user_id=%s: %s", user.id, exc)

    return {"status": "ok", "message": UNIFORM_OTP_REQUEST_MESSAGE}


@router.post("/verify")
def verify_email_otp_signin(
    body: OtpSignInVerifyRequest,
    request: Request,
    response: Response,
) -> TokenResponse:
    """Verify a 6-digit passwordless sign-in code and issue a normal token pair."""
    from local_rag.db.audit import audit_auth_event

    _ensure_identity_ready()
    email = _normalize_email(body.email)
    _check_rate_limit(request, scope="otp_verify", key=email)

    cleaned_code = body.code.strip()
    if not _OTP_RE.match(cleaned_code):
        raise HTTPException(status_code=400, detail="Enter the 6-digit sign-in code.")

    result = verify_and_consume_email_code(
        email=email,
        purpose=PURPOSE_OTP_LOGIN,
        code=cleaned_code,
    )
    if not result.ok or result.record is None:
        raise HTTPException(
            status_code=400,
            detail=_otp_error_detail(result.reason, result.attempts_remaining),
        )

    user = (
        get_user_by_id(result.record.user_id)
        if result.record.user_id
        else get_user_by_email(email)
    )
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid or expired sign-in code.")
    if _user_is_all_force_sso(user):
        raise HTTPException(
            status_code=403,
            detail="Your organization requires Single Sign-On. Use your organization sign-in link.",
        )

    actor_ip = resolve_client_ip(request)
    mfa_outcome = require_login_mfa(user, body.mfa_code, actor_ip=actor_ip)
    pair = _issue_token_pair(user, request=request, response=response)
    audit_auth_event(action="otp_login", user_id=user.id, actor_ip=actor_ip)
    log.info("[auth-otp] Passwordless email OTP login success user_id=%s", user.id)
    if mfa_outcome and mfa_outcome.used_recovery_code:
        return pair.model_copy(
            update={"recovery_codes_remaining": mfa_outcome.recovery_codes_remaining}
        )
    return pair
