"""Amazon-style progressive sign-in lookup, self-service signup, OTP verify, and password reset."""

from __future__ import annotations

import re
from typing import Any, Literal
from urllib.parse import quote

from api.deps.client_ip import resolve_client_ip
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from api.middleware.auth_rate_limit import login_rate_limit_status
from api.routes.auth import _client_ip, _ensure_identity_ready, _issue_token_pair
from api.services.auth_email_service import (
    EmailDeliveryError,
    is_smtp_configured,
    send_account_exists_email,
    send_password_reset_otp_email,
    send_signup_otp_email,
)
from api.services.personal_workspace_service import (
    is_self_signup_enabled,
    provision_personal_workspace,
    provision_workspace,
)
from local_rag.db.auth_email_code_store import (
    OTP_RESEND_COOLDOWN_SECONDS,
    OTP_TTL_MINUTES,
    PURPOSE_PASSWORD_RESET,
    PURPOSE_SIGNUP_VERIFY,
    create_email_code,
    get_latest_active_code,
    invalidate_active_codes,
    seconds_until_resend_allowed,
    verify_and_consume_email_code,
)
from local_rag.db.org_invitation_store import (
    OrgInvitation,
    get_invitation_by_token,
    invitation_is_open,
    mark_invitation_accepted,
)
from local_rag.db.org_security_config_store import default_org_security_config
from local_rag.db.org_sso_config_store import find_sso_org_by_email_domain
from local_rag.logger import log
from local_rag.security.org_security_policy import (
    _enforce_legacy_composition,
    effective_password_min_length,
    validate_password_against_policy,
)
from local_rag.security.password import hash_password
from local_rag.security.rate_limit.service import LoginRateLimitStatus
from local_rag.security.sso_policy import org_force_sso, password_login_blocked_for_org
from local_rag.security.user_store import (
    OrgGrant,
    User,
    change_user_password,
    create_user,
    create_user_with_password_hash,
    delete_user_by_id,
    get_user_by_email,
    get_user_by_id,
    get_user_org_grants,
    record_terms_acceptance,
    upsert_user_org_grant,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

CURRENT_TERMS_VERSION = "2026-12-25"

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_OTP_RE = re.compile(r"^\d{6}$")


class LookupRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class SignUpRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)
    workspace_type: Literal["personal", "team"] = "personal"
    company_name: str | None = Field(default=None, max_length=80)
    workspace_name: str | None = Field(default=None, max_length=80)
    invite_token: str | None = Field(default=None, max_length=256)
    accept_terms: bool = False
    terms_version: str | None = Field(default=None, max_length=32)
    cf_turnstile_token: str | None = Field(default=None, max_length=4096)


class VerifySignUpRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    code: str = Field(min_length=6, max_length=12)


class ResendSignUpRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    cf_turnstile_token: str | None = Field(default=None, max_length=4096)


class ResetPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    code: str = Field(min_length=6, max_length=12)
    new_password: str = Field(min_length=1, max_length=256)


def _normalize_email(raw: str) -> str:
    email = (raw or "").strip().lower()
    if not _EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    return email


def _check_rate_limit(request: Request, *, scope: str, key: str) -> None:
    status = login_rate_limit_status(client_ip=_client_ip(request), email=f"{scope}:{key}")
    if status == LoginRateLimitStatus.LIMITED:
        raise HTTPException(status_code=429, detail="Too many attempts. Wait a minute and try again.")
    if status == LoginRateLimitStatus.UNAVAILABLE:
        raise HTTPException(status_code=503, detail="Rate limiting service unavailable. Try again shortly.")


def _password_policy_payload() -> dict[str, Any]:
    policy = default_org_security_config("")
    legacy = _enforce_legacy_composition()
    return {
        "min_length": effective_password_min_length(policy, mfa_enforced=False),
        "require_numbers": bool(legacy and policy.password_require_numbers),
        "require_uppercase": bool(legacy and policy.password_require_uppercase),
        "require_special": bool(legacy and policy.password_require_special),
    }


def _otp_error_detail(reason: str, attempts_remaining: int) -> str:
    if reason == "locked":
        return "Too many incorrect verification attempts. Request a new code."
    if reason == "expired":
        return "This verification code has expired. Request a new code."
    if attempts_remaining > 0:
        suffix = "attempt" if attempts_remaining == 1 else "attempts"
        return f"Invalid verification code. {attempts_remaining} {suffix} remaining."
    return "Invalid or expired verification code."


def _verification_required_response(email: str) -> dict[str, Any]:
    return {
        "status": "verification_required",
        "email": email,
        "expires_in_seconds": OTP_TTL_MINUTES * 60,
        "resend_cooldown_seconds": OTP_RESEND_COOLDOWN_SECONDS,
    }


def _record_decoy_cooldown(email: str, purpose: str) -> None:
    """Persist and immediately invalidate a decoy OTP row so cooldown timing matches real accounts."""
    create_email_code(email=email, purpose=purpose, payload={"decoy": True})
    invalidate_active_codes(email, purpose)


def _user_is_all_force_sso(user: User) -> bool:
    if user.is_platform_admin:
        return False
    grants = get_user_org_grants(user.id)
    return bool(grants) and all(org_force_sso(grant.org_id) for grant in grants)


def _resolve_signup_invitation(invite_token: str | None, email: str) -> OrgInvitation | None:
    cleaned = (invite_token or "").strip()
    if not cleaned:
        return None
    invitation = get_invitation_by_token(cleaned)
    if invitation is None or not invitation_is_open(invitation):
        raise HTTPException(status_code=400, detail="Invitation is invalid or expired.")
    if invitation.email.strip().lower() != email:
        raise HTTPException(status_code=400, detail="Invitation is invalid or expired.")
    if password_login_blocked_for_org(invitation.org_id):
        raise HTTPException(
            status_code=400,
            detail="This organization requires SSO. Accept your invitation using SSO.",
        )
    return invitation


def _org_display_name(org_id: str) -> str:
    try:
        from local_rag.workspace.loader import load_workspace

        org = load_workspace().organization_by_id(org_id)
        name = str(getattr(org, "display_name", "") or "").strip()
        if name:
            return name
    except Exception:
        pass
    return org_id


@router.get("/public-config")
def get_public_auth_config() -> dict[str, Any]:
    smtp_ready = is_smtp_configured()
    return {
        "self_signup_enabled": is_self_signup_enabled(),
        "email_delivery_configured": smtp_ready,
        "email_verification_required": smtp_ready,
        "password_reset_enabled": smtp_ready,
        "password_policy": _password_policy_payload(),
        "terms_version": CURRENT_TERMS_VERSION,
        "turnstile_site_key": __import__("local_rag.security.turnstile", fromlist=["get_turnstile_site_key"]).get_turnstile_site_key(),
    }


@router.post("/lookup")
def lookup_auth_identifier(body: LookupRequest, request: Request) -> dict[str, Any]:
    """Step 1 of Amazon-style sign-in: discover enterprise SSO by domain without leaking account existence."""
    email = _normalize_email(body.email)
    _check_rate_limit(request, scope="lookup", key=email)

    domain = email.rsplit("@", 1)[1]
    sso_match = find_sso_org_by_email_domain(domain)
    if sso_match is not None:
        org_id = str(sso_match["org_id"])
        return {
            "next_step": "sso",
            "sso": {
                "org_id": org_id,
                "provider": str(sso_match["provider"]),
                "force_sso": bool(sso_match["force_sso"]),
                "authorize_url": f"/api/auth/sso/{quote(org_id, safe='')}/authorize",
            },
        }
    return {"next_step": "password", "sso": None}


@router.post("/signup")
def signup_account(body: SignUpRequest, request: Request, response: Response) -> dict[str, Any]:
    """Open self-service sign-up with SMTP 6-digit OTP verification or instant workspace fallback."""
    _ensure_identity_ready()
    if not is_self_signup_enabled():
        raise HTTPException(status_code=403, detail="Self-service sign-up is disabled on this server.")

    from local_rag.security.turnstile import require_turnstile_verification

    email = _normalize_email(body.email)
    require_turnstile_verification(body.cf_turnstile_token, request=request)
    _check_rate_limit(request, scope="signup", key=email)

    display_name = body.name.strip()
    if not display_name:
        raise HTTPException(status_code=400, detail="Enter your name.")

    if not body.accept_terms:
        raise HTTPException(
            status_code=400,
            detail="You must accept the Terms of Service and Privacy Policy to create an account.",
        )
    workspace_type = body.workspace_type
    company_name = (body.company_name or "").strip() or None
    workspace_name = (body.workspace_name or "").strip() or None
    invite_token = (body.invite_token or "").strip() or None
    terms_version = (body.terms_version or "").strip() or CURRENT_TERMS_VERSION
    try:
        validate_password_against_policy(body.password, default_org_security_config(""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    invitation = _resolve_signup_invitation(invite_token, email)
    if invitation is None and workspace_type == "team" and not (company_name or workspace_name):
        raise HTTPException(status_code=400, detail="Enter your company or team workspace name.")

    existing_user = get_user_by_email(email)
    if existing_user is not None:
        if is_smtp_configured():
            _record_decoy_cooldown(email, PURPOSE_SIGNUP_VERIFY)
            try:
                send_account_exists_email(to_email=email, display_name=existing_user.display_name)
            except EmailDeliveryError:
                log.warning("[auth_signup] Account-exists notice email failed to=%s", email)
        return _verification_required_response(email)

    if is_smtp_configured():
        password_hashed = hash_password(body.password)
        otp_payload: dict[str, Any] = {
            "display_name": display_name,
            "workspace_type": workspace_type,
            "company_name": company_name,
            "workspace_name": workspace_name,
            "password_hash": password_hashed,
            "terms_version": terms_version,
        }
        if invite_token is not None:
            otp_payload["invite_token"] = invite_token
        code, _record = create_email_code(
            email=email,
            purpose=PURPOSE_SIGNUP_VERIFY,
            payload=otp_payload,
        )
        try:
            send_signup_otp_email(to_email=email, code=code, display_name=display_name)
        except EmailDeliveryError as exc:
            invalidate_active_codes(email, PURPOSE_SIGNUP_VERIFY)
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return _verification_required_response(email)

    if invitation is not None:
        user = create_user(
            email,
            body.password,
            display_name=display_name,
            org_ids=[OrgGrant(org_id=invitation.org_id, role=invitation.role)],
            must_change_password=False,
            skip_password_policy=True,
        )
        record_terms_acceptance(user.id, terms_version)
        if not mark_invitation_accepted(invitation.id):
            try:
                delete_user_by_id(user.id)
            except Exception:
                pass
            raise HTTPException(status_code=400, detail="Invitation is invalid or expired.")
        tokens = _issue_token_pair(user, explicit_org_id=invitation.org_id, request=request, response=response)
        return {
            "status": "authenticated",
            **tokens.model_dump(),
            "org_id": invitation.org_id,
            "workspace_name": _org_display_name(invitation.org_id),
            "email_verification_pending_smtp": True,
        }

    user = create_user(
        email,
        body.password,
        display_name=display_name,
        skip_password_policy=True,
    )
    record_terms_acceptance(user.id, terms_version)
    try:
        if workspace_type == "team":
            org_id, provisioned_name = provision_workspace(
                user_id=user.id,
                email=email,
                display_name=display_name,
                workspace_name=workspace_name,
                workspace_type="team",
                company_name=company_name,
            )
        else:
            org_id, provisioned_name = provision_personal_workspace(
                user_id=user.id,
                email=email,
                display_name=display_name,
                workspace_name=workspace_name,
            )
    except Exception as exc:
        try:
            delete_user_by_id(user.id)
        except Exception:
            pass
        log.error("[auth_signup] Personal workspace provisioning failed email=%s err=%s", email, exc)
        raise HTTPException(status_code=500, detail="Could not create your workspace. Try again.") from exc

    tokens = _issue_token_pair(user, explicit_org_id=org_id, request=request, response=response)
    return {
        "status": "authenticated",
        **tokens.model_dump(),
        "org_id": org_id,
        "workspace_name": provisioned_name,
        "email_verification_pending_smtp": True,
    }


@router.post("/signup/verify")
def verify_signup_code(body: VerifySignUpRequest, request: Request, response: Response) -> dict[str, Any]:
    """Verify 6-digit signup OTP, atomically create user + workspace (or invited org), and issue tokens."""
    _ensure_identity_ready()
    if not is_self_signup_enabled():
        raise HTTPException(status_code=403, detail="Self-service sign-up is disabled on this server.")

    email = _normalize_email(body.email)
    _check_rate_limit(request, scope="signup_verify", key=email)

    cleaned_code = body.code.strip()
    if not _OTP_RE.match(cleaned_code):
        raise HTTPException(status_code=400, detail="Enter the 6-digit verification code.")

    result = verify_and_consume_email_code(
        email=email,
        purpose=PURPOSE_SIGNUP_VERIFY,
        code=cleaned_code,
    )
    if not result.ok or result.record is None:
        raise HTTPException(
            status_code=400,
            detail=_otp_error_detail(result.reason, result.attempts_remaining),
        )

    payload = result.record.payload or {}
    if payload.get("decoy"):
        raise HTTPException(status_code=400, detail="Invalid or expired verification code.")
    password_hashed = str(payload.get("password_hash") or "").strip()
    display_name = str(payload.get("display_name") or "").strip() or None
    workspace_type = str(payload.get("workspace_type") or "personal").strip().lower()
    company_name = str(payload.get("company_name") or "").strip() or None
    workspace_name = str(payload.get("workspace_name") or "").strip() or None
    invite_token = str(payload.get("invite_token") or "").strip() or None
    terms_version = str(payload.get("terms_version") or "").strip() or CURRENT_TERMS_VERSION
    if not password_hashed:
        raise HTTPException(status_code=400, detail="Verification session expired. Start sign-up again.")

    if get_user_by_email(email) is not None:
        raise HTTPException(status_code=400, detail="Invalid or expired verification code.")

    invitation = _resolve_signup_invitation(invite_token, email)

    user = create_user_with_password_hash(
        email,
        password_hashed,
        display_name=display_name,
        email_verified=True,
    )
    record_terms_acceptance(user.id, terms_version)
    if invitation is not None:
        try:
            upsert_user_org_grant(user.id, invitation.org_id, invitation.role)
            if not mark_invitation_accepted(invitation.id):
                raise ValueError("Invitation is invalid or expired.")
        except Exception as exc:
            try:
                delete_user_by_id(user.id)
            except Exception:
                pass
            raise HTTPException(status_code=400, detail="Invitation is invalid or expired.") from exc
        tokens = _issue_token_pair(user, explicit_org_id=invitation.org_id, request=request, response=response)
        return {
            "status": "authenticated",
            **tokens.model_dump(),
            "org_id": invitation.org_id,
            "workspace_name": _org_display_name(invitation.org_id),
            "email_verification_pending_smtp": False,
        }

    try:
        if workspace_type == "team":
            org_id, provisioned_name = provision_workspace(
                user_id=user.id,
                email=email,
                display_name=display_name,
                workspace_name=workspace_name,
                workspace_type="team",
                company_name=company_name,
            )
        else:
            org_id, provisioned_name = provision_personal_workspace(
                user_id=user.id,
                email=email,
                display_name=display_name,
                workspace_name=workspace_name,
            )
    except Exception as exc:
        try:
            delete_user_by_id(user.id)
        except Exception:
            pass
        log.error("[auth_signup] Workspace provisioning failed after verify email=%s err=%s", email, exc)
        raise HTTPException(status_code=500, detail="Could not create your workspace. Try again.") from exc

    tokens = _issue_token_pair(user, explicit_org_id=org_id, request=request, response=response)
    return {
        "status": "authenticated",
        **tokens.model_dump(),
        "org_id": org_id,
        "workspace_name": provisioned_name,
        "email_verification_pending_smtp": False,
    }


@router.post("/signup/resend")
def resend_signup_code(body: ResendSignUpRequest, request: Request) -> dict[str, Any]:
    """Invalidate prior signup OTP and send a fresh 6-digit code after 60-second cooldown."""
    _ensure_identity_ready()
    if not is_self_signup_enabled():
        raise HTTPException(status_code=403, detail="Self-service sign-up is disabled on this server.")
    if not is_smtp_configured():
        raise HTTPException(
            status_code=503,
            detail="Email delivery is not configured on this server.",
        )

    email = _normalize_email(body.email)
    _check_rate_limit(request, scope="signup_resend", key=email)

    wait_seconds = seconds_until_resend_allowed(email, PURPOSE_SIGNUP_VERIFY)
    if wait_seconds > 0:
        raise HTTPException(
            status_code=429,
            detail=f"Please wait {wait_seconds} seconds before requesting another code.",
            headers={"Retry-After": str(wait_seconds)},
        )

    existing = get_latest_active_code(email, PURPOSE_SIGNUP_VERIFY)
    if existing is None or not existing.payload or existing.payload.get("decoy") or not existing.payload.get("password_hash"):
        if get_user_by_email(email) is not None:
            _record_decoy_cooldown(email, PURPOSE_SIGNUP_VERIFY)
            return _verification_required_response(email)
        raise HTTPException(
            status_code=400,
            detail="No pending verification found for this email. Start sign-up again.",
        )

    code, _record = create_email_code(
        email=email,
        purpose=PURPOSE_SIGNUP_VERIFY,
        payload=existing.payload,
    )
    display_name = str(existing.payload.get("display_name") or "").strip() or None
    try:
        send_signup_otp_email(to_email=email, code=code, display_name=display_name)
    except EmailDeliveryError as exc:
        invalidate_active_codes(email, PURPOSE_SIGNUP_VERIFY)
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return _verification_required_response(email)


@router.post("/forgot-password")
def forgot_password(body: ForgotPasswordRequest, request: Request) -> dict[str, Any]:
    """Send a 6-digit password reset OTP when SMTP is configured (strict anti-enumeration)."""
    _ensure_identity_ready()
    from local_rag.security.turnstile import require_turnstile_verification

    email = _normalize_email(body.email)
    require_turnstile_verification(body.cf_turnstile_token, request=request)
    _check_rate_limit(request, scope="forgot_pw", key=email)

    if not is_smtp_configured():
        raise HTTPException(
            status_code=503,
            detail=(
                "Automated email password reset is not enabled on this server yet. "
                "Contact your workspace administrator."
            ),
        )

    wait_seconds = seconds_until_resend_allowed(email, PURPOSE_PASSWORD_RESET)
    if wait_seconds > 0:
        raise HTTPException(
            status_code=429,
            detail=f"Please wait {wait_seconds} seconds before requesting another code.",
            headers={"Retry-After": str(wait_seconds)},
        )

    user = get_user_by_email(email)
    if user is not None and user.is_active and not _user_is_all_force_sso(user):
        code, _record = create_email_code(
            email=email,
            purpose=PURPOSE_PASSWORD_RESET,
            user_id=user.id,
        )
        try:
            send_password_reset_otp_email(
                to_email=email,
                code=code,
                display_name=user.display_name,
            )
        except EmailDeliveryError:
            log.warning("[auth_reset] Password reset email delivery failed to=%s", email)
            invalidate_active_codes(email, PURPOSE_PASSWORD_RESET)
    else:
        _record_decoy_cooldown(email, PURPOSE_PASSWORD_RESET)

    return {
        "status": "code_sent",
        "message": "If an account exists for that email, a 6-digit verification code has been sent.",
        "expires_in_seconds": OTP_TTL_MINUTES * 60,
        "resend_cooldown_seconds": OTP_RESEND_COOLDOWN_SECONDS,
    }


@router.post("/reset-password")
def reset_password(body: ResetPasswordRequest, request: Request) -> dict[str, Any]:
    """Verify 6-digit reset OTP, update password, re-enable password login, and revoke all sessions."""
    _ensure_identity_ready()
    email = _normalize_email(body.email)
    _check_rate_limit(request, scope="reset_pw", key=email)

    if not is_smtp_configured():
        raise HTTPException(
            status_code=503,
            detail=(
                "Automated email password reset is not enabled on this server yet. "
                "Contact your workspace administrator."
            ),
        )

    cleaned_code = body.code.strip()
    if not _OTP_RE.match(cleaned_code):
        raise HTTPException(status_code=400, detail="Enter the 6-digit verification code.")

    try:
        validate_password_against_policy(body.new_password, default_org_security_config(""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    result = verify_and_consume_email_code(
        email=email,
        purpose=PURPOSE_PASSWORD_RESET,
        code=cleaned_code,
    )
    if not result.ok or result.record is None or (result.record.payload or {}).get("decoy"):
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
        raise HTTPException(status_code=400, detail="Invalid or expired verification code.")
    if _user_is_all_force_sso(user):
        raise HTTPException(
            status_code=403,
            detail="This organization requires SSO. Password reset is not available.",
        )

    try:
        change_user_password(user.id, body.new_password, enable_password_login=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    from local_rag.db.audit import audit_auth_event

    from api.services.auth_security_alerts import send_password_changed_alert_email

    actor_ip = resolve_client_ip(request)
    audit_auth_event(action="password_reset", user_id=user.id, actor_ip=actor_ip)
    send_password_changed_alert_email(to_email=user.email, display_name=user.display_name, reason="reset", ip_address=actor_ip)
    return {
        "status": "password_reset",
        "message": "Your password has been updated. Sign in with your new password.",
    }
