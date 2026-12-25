"""Session management, logout-all, email verification resend, and email change OTP routes."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

from api.deps.auth import AuthenticatedUser, require_authenticated_user
from api.deps.client_ip import resolve_client_ip
from api.openapi_responses import (
    RESPONSE_400,
    RESPONSE_401,
    RESPONSE_403,
    RESPONSE_404,
    RESPONSE_503,
    merge_responses,
)
from api.services.auth_email_service import (
    is_smtp_configured,
    send_email_change_notice_email,
    send_email_change_otp_email,
    send_verify_email_otp_email,
)
from local_rag.db.audit import audit_auth_event
from local_rag.db.auth_email_code_store import (
    OTP_RESEND_COOLDOWN_SECONDS,
    PURPOSE_EMAIL_CHANGE,
    PURPOSE_EMAIL_VERIFY,
    create_email_code,
    seconds_until_resend_allowed,
    verify_and_consume_email_code,
)
from local_rag.db.postgres import is_postgres_store_enabled
from local_rag.logger import log
from local_rag.security.jwt_auth import (
    decode_access_token_allow_expired,
    is_jwt_configured,
    resolve_bearer_token,
)
from local_rag.security.password import verify_password_or_dummy
from local_rag.security.session_store import (
    list_active_sessions,
    mark_user_email_verified,
    revoke_user_session,
    update_user_email,
)
from local_rag.security.jwt_denylist import deny_access_token_jti
from local_rag.security.user_store import (
    bump_token_version,
    get_user_by_email,
    get_user_by_id,
    revoke_all_refresh_tokens_for_user,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class SessionItemResponse(BaseModel):
    id: str
    created_at: str
    expires_at: str
    last_used_at: str
    user_agent: str | None = None
    ip_address: str | None = None
    is_current: bool = False


class SessionsListResponse(BaseModel):
    sessions: list[SessionItemResponse]


class EmailVerifyConfirmRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=16)


class EmailChangeRequestBody(BaseModel):
    new_email: str = Field(..., min_length=3, max_length=254)
    current_password: str = Field(default="", max_length=256)


class EmailChangeConfirmBody(BaseModel):
    new_email: str = Field(..., min_length=3, max_length=254)
    code: str = Field(..., min_length=6, max_length=16)


def _ensure_identity_ready() -> None:
    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=503,
            detail="User authentication requires PROJECT_STORE=postgres and DATABASE_URL.",
        )
    if not is_jwt_configured():
        raise HTTPException(
            status_code=503,
            detail="JWT_SECRET_KEY must be set (minimum 32 characters).",
        )


@router.get("/sessions", responses=merge_responses(RESPONSE_503, RESPONSE_401))
def get_sessions(
    request: Request,
    current: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
    x_refresh_token: Annotated[str | None, Header(alias="X-Refresh-Token")] = None,
) -> SessionsListResponse:
    from api.services.auth_cookies import get_refresh_token_from_cookie

    _ensure_identity_ready()
    current_rt = x_refresh_token or get_refresh_token_from_cookie(request)
    records = list_active_sessions(current.user_id, current_refresh_token=current_rt)
    return SessionsListResponse(
        sessions=[
            SessionItemResponse(
                id=s.id,
                created_at=s.created_at.isoformat(),
                expires_at=s.expires_at.isoformat(),
                last_used_at=s.last_used_at.isoformat(),
                user_agent=s.user_agent,
                ip_address=s.ip_address,
                is_current=s.is_current,
            )
            for s in records
        ]
    )


@router.delete(
    "/sessions/{session_id}",
    responses=merge_responses(RESPONSE_503, RESPONSE_401, RESPONSE_404),
)
def delete_session(
    request: Request,
    session_id: str,
    current: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, object]:
    _ensure_identity_ready()
    revoked = revoke_user_session(current.user_id, session_id)
    if not revoked:
        raise HTTPException(status_code=404, detail="Session not found or already revoked.")
    audit_auth_event(
        action="session_revoke",
        user_id=current.user_id,
        actor_ip=resolve_client_ip(request),
        resource_id=session_id,
    )
    return {"status": "revoked", "session_id": session_id}


@router.post("/logout-all", responses=merge_responses(RESPONSE_503, RESPONSE_401))
def logout_all(
    request: Request,
    current: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> dict[str, object]:
    _ensure_identity_ready()
    revoked_count = revoke_all_refresh_tokens_for_user(current.user_id)
    bump_token_version(current.user_id)
    access_token = resolve_bearer_token(authorization)
    if access_token:
        claims = decode_access_token_allow_expired(access_token)
        if claims is not None:
            deny_access_token_jti(claims.jti, expires_at_unix=claims.exp)
    audit_auth_event(
        action="logout_all",
        user_id=current.user_id,
        actor_ip=resolve_client_ip(request),
        metadata={"revoked_sessions": revoked_count},
    )
    log.info("Logout all devices user_id=%s revoked=%d", current.user_id, revoked_count)
    return {"status": "logged_out_all", "revoked_sessions": revoked_count}


@router.post(
    "/email-verify/resend",
    responses=merge_responses(RESPONSE_503, RESPONSE_401, RESPONSE_400),
)
def resend_email_verification(
    request: Request,
    current: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, object]:
    _ensure_identity_ready()
    user = get_user_by_id(current.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=403, detail="Account is inactive.")
    if getattr(user, "email_verified", True):
        return {"status": "already_verified", "message": "Your email address is already verified."}
    if not is_smtp_configured():
        raise HTTPException(
            status_code=503,
            detail="Email delivery is not configured on this server.",
        )
    wait = seconds_until_resend_allowed(user.email, PURPOSE_EMAIL_VERIFY)
    if wait > 0:
        raise HTTPException(
            status_code=429,
            detail=f"Please wait {wait} seconds before requesting another verification code.",
            headers={"Retry-After": str(wait)},
        )
    code, _rec = create_email_code(
        email=user.email,
        purpose=PURPOSE_EMAIL_VERIFY,
        user_id=user.id,
    )
    send_verify_email_otp_email(to_email=user.email, code=code, display_name=user.display_name)
    audit_auth_event(
        action="email_verify_sent",
        user_id=user.id,
        actor_ip=resolve_client_ip(request),
    )
    return {
        "status": "sent",
        "resend_cooldown_seconds": OTP_RESEND_COOLDOWN_SECONDS,
        "message": f"A 6-digit verification code was sent to {user.email}.",
    }


@router.post(
    "/email-verify/confirm",
    responses=merge_responses(RESPONSE_503, RESPONSE_401, RESPONSE_400),
)
def confirm_email_verification(
    request: Request,
    body: EmailVerifyConfirmRequest,
    current: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, object]:
    _ensure_identity_ready()
    user = get_user_by_id(current.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=403, detail="Account is inactive.")
    result = verify_and_consume_email_code(
        email=user.email,
        purpose=PURPOSE_EMAIL_VERIFY,
        code=body.code.strip(),
    )
    if not result.ok:
        raise HTTPException(status_code=400, detail="Invalid or expired verification code.")
    mark_user_email_verified(user.id)
    audit_auth_event(
        action="email_verified",
        user_id=user.id,
        actor_ip=resolve_client_ip(request),
    )
    return {"status": "verified", "email_verified": True}


@router.post(
    "/email-change/request",
    responses=merge_responses(RESPONSE_503, RESPONSE_401, RESPONSE_403, RESPONSE_400),
)
def request_email_change(
    request: Request,
    body: EmailChangeRequestBody,
    current: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, object]:
    _ensure_identity_ready()
    user = get_user_by_id(current.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=403, detail="Account is inactive.")
    new_email = str(body.new_email).strip().lower()
    if new_email == user.email.strip().lower():
        raise HTTPException(status_code=400, detail="New email must differ from your current email.")
    has_password = bool(getattr(user, "password_login_enabled", True) and user.password_hash)
    if has_password:
        if not verify_password_or_dummy(body.current_password, user.password_hash):
            raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if get_user_by_email(new_email) is not None:
        raise HTTPException(status_code=409, detail="That email address is already in use.")
    if not is_smtp_configured():
        raise HTTPException(
            status_code=503,
            detail="Email delivery is not configured on this server.",
        )
    wait = seconds_until_resend_allowed(new_email, PURPOSE_EMAIL_CHANGE)
    if wait > 0:
        raise HTTPException(
            status_code=429,
            detail=f"Please wait {wait} seconds before requesting another code.",
            headers={"Retry-After": str(wait)},
        )
    code, _rec = create_email_code(
        email=new_email,
        purpose=PURPOSE_EMAIL_CHANGE,
        user_id=user.id,
        payload={"user_id": user.id, "old_email": user.email},
    )
    send_email_change_otp_email(to_email=new_email, code=code, display_name=user.display_name)
    audit_auth_event(
        action="email_change_requested",
        user_id=user.id,
        actor_ip=resolve_client_ip(request),
    )
    return {
        "status": "verification_required",
        "new_email": new_email,
        "resend_cooldown_seconds": OTP_RESEND_COOLDOWN_SECONDS,
        "message": f"A 6-digit verification code was sent to {new_email}.",
    }


@router.post(
    "/email-change/confirm",
    responses=merge_responses(RESPONSE_503, RESPONSE_401, RESPONSE_403, RESPONSE_400),
)
def confirm_email_change(
    response: Response,
    request: Request,
    body: EmailChangeConfirmBody,
    current: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, object]:
    _ensure_identity_ready()
    user = get_user_by_id(current.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=403, detail="Account is inactive.")
    new_email = str(body.new_email).strip().lower()
    result = verify_and_consume_email_code(
        email=new_email,
        purpose=PURPOSE_EMAIL_CHANGE,
        code=body.code.strip(),
    )
    if not result.ok or result.record is None or result.record.user_id != user.id:
        raise HTTPException(status_code=400, detail="Invalid or expired verification code.")
    old_email = user.email
    try:
        updated = update_user_email(user.id, new_email)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if is_smtp_configured():
        try:
            send_email_change_notice_email(
                to_email=old_email,
                new_email=updated.email,
                display_name=updated.display_name,
            )
        except Exception as exc:
            log.warning("[auth] Failed to notify old email after change user_id=%s err=%s", user.id, exc)
    audit_auth_event(
        action="email_changed",
        user_id=user.id,
        actor_ip=resolve_client_ip(request),
    )
    from api.routes.auth import _issue_token_pair

    tokens = _issue_token_pair(updated, request=request, response=response)
    return {
        "status": "changed",
        "email": updated.email,
        "access_token": tokens.access_token,
        "refresh_token": tokens.refresh_token,
        "expires_in": tokens.expires_in,
    }
