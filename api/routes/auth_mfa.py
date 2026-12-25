"""MFA lifecycle endpoints: status, setup, confirm, disable, recovery codes, admin reset."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from api.deps.auth import AuthenticatedUser, require_authenticated_user
from api.deps.admin import require_admin
from api.deps.client_ip import resolve_client_ip
from api.openapi_responses import (
    RESPONSE_400,
    RESPONSE_401,
    RESPONSE_403,
    RESPONSE_404,
    RESPONSE_503,
    merge_responses,
)
from local_rag.db.audit import audit_auth_event
from local_rag.db.postgres import is_postgres_store_enabled
from local_rag.logger import log
from local_rag.security.auth_policy import mfa_enrollment_required
from local_rag.security.jwt_auth import is_jwt_configured
from local_rag.security.password import verify_password_or_dummy
from local_rag.security.user_mfa_store import (
    begin_user_mfa_setup,
    confirm_user_mfa_setup_with_recovery_codes,
    count_remaining_recovery_codes,
    disable_user_mfa,
    is_user_mfa_verified,
    regenerate_user_recovery_codes,
    reset_user_mfa,
    verify_user_mfa_code,
)
from local_rag.security.user_store import get_user_by_id
from local_rag.security.mfa_totp import provisioning_uri

router = APIRouter(prefix="/api/auth", tags=["auth"])


class MfaSetupResponse(BaseModel):
    secret: str
    provisioning_uri: str


class MfaConfirmRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=16)


class MfaDisableRequest(BaseModel):
    current_password: str = Field(default="", max_length=256)
    mfa_code: str = Field(default="", max_length=32)


class MfaStatusResponse(BaseModel):
    enrolled: bool
    verified: bool
    enrollment_required: bool
    recovery_codes: list[str] | None = None
    recovery_codes_remaining: int = 0


class AdminMfaResetRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=64)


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


@router.get("/mfa/status", responses=merge_responses(RESPONSE_503, RESPONSE_401))
def mfa_status(
    current: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> MfaStatusResponse:
    _ensure_identity_ready()
    user = get_user_by_id(current.user_id)
    enrolled = is_user_mfa_verified(current.user_id)
    return MfaStatusResponse(
        enrolled=enrolled,
        verified=enrolled,
        enrollment_required=bool(user is not None and mfa_enrollment_required(user)),
        recovery_codes_remaining=count_remaining_recovery_codes(current.user_id) if enrolled else 0,
    )


@router.post("/mfa/setup", responses=merge_responses(RESPONSE_503, RESPONSE_401))
def mfa_setup(
    current: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> MfaSetupResponse:
    _ensure_identity_ready()
    secret = begin_user_mfa_setup(current.user_id)
    return MfaSetupResponse(
        secret=secret,
        provisioning_uri=provisioning_uri(secret_b32=secret, account=current.email),
    )


@router.post("/mfa/confirm", responses=merge_responses(RESPONSE_503, RESPONSE_401, RESPONSE_400))
def mfa_confirm(
    request: Request,
    body: MfaConfirmRequest,
    current: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> MfaStatusResponse:
    _ensure_identity_ready()
    recovery_codes = confirm_user_mfa_setup_with_recovery_codes(current.user_id, body.code)
    if recovery_codes is None:
        raise HTTPException(status_code=400, detail="Invalid or already-used MFA code.")
    user = get_user_by_id(current.user_id)
    enrolled = is_user_mfa_verified(current.user_id)
    audit_auth_event(
        action="mfa_enroll",
        user_id=current.user_id,
        actor_ip=resolve_client_ip(request),
    )
    return MfaStatusResponse(
        enrolled=enrolled,
        verified=enrolled,
        enrollment_required=bool(user is not None and mfa_enrollment_required(user)),
        recovery_codes=recovery_codes,
        recovery_codes_remaining=len(recovery_codes),
    )


@router.post(
    "/mfa/disable",
    responses=merge_responses(RESPONSE_503, RESPONSE_401, RESPONSE_403, RESPONSE_400),
)
def mfa_disable(
    request: Request,
    body: MfaDisableRequest,
    current: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> MfaStatusResponse:
    _ensure_identity_ready()
    user = get_user_by_id(current.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=403, detail="Account is inactive.")
    if mfa_enrollment_required(user):
        raise HTTPException(
            status_code=403,
            detail="Multi-factor authentication is required by your organization or role and cannot be disabled.",
        )
    if not is_user_mfa_verified(user.id):
        return MfaStatusResponse(
            enrolled=False,
            verified=False,
            enrollment_required=False,
            recovery_codes_remaining=0,
        )
    # Require either current password (for password-enabled users) or a valid MFA code
    has_password = bool(getattr(user, "password_login_enabled", True) and user.password_hash)
    if has_password and body.current_password:
        if not verify_password_or_dummy(body.current_password, user.password_hash):
            raise HTTPException(status_code=401, detail="Current password is incorrect.")
    elif body.mfa_code.strip():
        if not verify_user_mfa_code(user.id, body.mfa_code.strip()):
            raise HTTPException(status_code=401, detail="Invalid authenticator or recovery code.")
    else:
        raise HTTPException(
            status_code=400,
            detail="Confirm with your current password or an authenticator code to disable MFA.",
        )
    disable_user_mfa(user.id)
    audit_auth_event(
        action="mfa_disable",
        user_id=user.id,
        actor_ip=resolve_client_ip(request),
    )
    log.info("[security] User disabled MFA user_id=%s", user.id)
    return MfaStatusResponse(
        enrolled=False,
        verified=False,
        enrollment_required=False,
        recovery_codes_remaining=0,
    )


@router.post(
    "/mfa/recovery-codes/regenerate",
    responses=merge_responses(RESPONSE_503, RESPONSE_401, RESPONSE_400),
)
def mfa_regenerate_recovery_codes(
    request: Request,
    current: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, list[str]]:
    _ensure_identity_ready()
    try:
        codes = regenerate_user_recovery_codes(current.user_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit_auth_event(
        action="mfa_recovery_regenerate",
        user_id=current.user_id,
        actor_ip=resolve_client_ip(request),
    )
    return {"recovery_codes": codes}


@router.post(
    "/mfa/admin/reset",
    responses=merge_responses(RESPONSE_503, RESPONSE_403, RESPONSE_404),
)
def mfa_admin_reset(
    request: Request,
    body: AdminMfaResetRequest,
    _: Annotated[None, Depends(require_admin)],
) -> dict[str, object]:
    _ensure_identity_ready()
    target = get_user_by_id(body.user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")
    cleared = reset_user_mfa(target.id)
    audit_auth_event(
        action="mfa_admin_reset",
        user_id=target.id,
        actor_ip=resolve_client_ip(request),
        metadata={"cleared": cleared},
    )
    log.info("[security] Admin reset MFA target_user_id=%s cleared=%s", target.id, cleared)
    return {"user_id": target.id, "mfa_reset": True}
