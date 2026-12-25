"""WebAuthn / FIDO2 passkey routes under /api/auth/passkeys."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from api.deps.auth import AuthenticatedUser, require_authenticated_user
from api.deps.client_ip import resolve_client_ip
from api.middleware.auth_rate_limit import login_rate_limit_status
from api.routes.auth import TokenResponse, _ensure_identity_ready, _issue_token_pair
from api.services.login_mfa import require_login_mfa
from api.services.passkeys import (
    finish_passkey_login_with_uv,
    finish_passkey_registration,
    list_passkeys_payload,
    remove_passkey,
    start_passkey_login,
    start_passkey_registration,
)
from local_rag.security.user_store import get_user_by_id

router = APIRouter(prefix="/api/auth/passkeys", tags=["auth"])


class PasskeyRegisterVerifyRequest(BaseModel):
    credential: dict[str, Any]
    name: str | None = Field(default="Passkey", max_length=100)


class PasskeyLoginOptionsRequest(BaseModel):
    email: str | None = Field(default=None, max_length=254)


class PasskeyLoginVerifyRequest(BaseModel):
    credential: dict[str, Any]
    mfa_code: str | None = Field(default=None, min_length=6, max_length=32)


def _check_rate_limit(request: Request, *, scope: str, key: str = "") -> None:
    from local_rag.security.rate_limit.service import LoginRateLimitStatus

    status = login_rate_limit_status(client_ip=resolve_client_ip(request), email=f"{scope}:{key}")
    if status == LoginRateLimitStatus.LIMITED:
        raise HTTPException(status_code=429, detail="Too many attempts. Wait a minute and try again.")
    if status == LoginRateLimitStatus.UNAVAILABLE:
        raise HTTPException(status_code=503, detail="Rate limiting service unavailable. Try again shortly.")


@router.get("")
def list_my_passkeys(
    auth: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, Any]:
    _ensure_identity_ready()
    user = get_user_by_id(auth.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is inactive.")
    return list_passkeys_payload(user)


@router.post("/register/options")
def passkey_register_options(
    request: Request,
    auth: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, Any]:
    _ensure_identity_ready()
    user = get_user_by_id(auth.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is inactive.")
    return start_passkey_registration(user, request)


@router.post("/register/verify")
def passkey_register_verify(
    body: PasskeyRegisterVerifyRequest,
    request: Request,
    auth: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, Any]:
    from local_rag.db.audit import audit_auth_event

    _ensure_identity_ready()
    user = get_user_by_id(auth.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is inactive.")
    result = finish_passkey_registration(
        user=user,
        credential=body.credential,
        name=body.name,
        request=request,
    )
    audit_auth_event(
        action="passkey_registered",
        user_id=user.id,
        actor_ip=resolve_client_ip(request),
        metadata={"passkey_id": result["passkey"]["id"]},
    )
    return result


@router.delete("/{passkey_id}")
def delete_my_passkey(
    passkey_id: str,
    request: Request,
    auth: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, Any]:
    from local_rag.db.audit import audit_auth_event

    _ensure_identity_ready()
    user = get_user_by_id(auth.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is inactive.")
    result = remove_passkey(user, passkey_id)
    audit_auth_event(
        action="passkey_deleted",
        user_id=user.id,
        actor_ip=resolve_client_ip(request),
        metadata={"passkey_id": passkey_id},
    )
    return result


@router.post("/login/options")
def passkey_login_options(
    body: PasskeyLoginOptionsRequest,
    request: Request,
) -> dict[str, Any]:
    _ensure_identity_ready()
    _check_rate_limit(request, scope="passkey_options", key=(body.email or "").strip().lower())
    return start_passkey_login(body.email, request)


@router.post("/login/verify")
def passkey_login_verify(
    body: PasskeyLoginVerifyRequest,
    request: Request,
    response: Response,
) -> TokenResponse:
    from local_rag.db.audit import audit_auth_event

    _ensure_identity_ready()
    _check_rate_limit(request, scope="passkey_verify")
    actor_ip = resolve_client_ip(request)
    user, uv_satisfied = finish_passkey_login_with_uv(body.credential, request)
    if not uv_satisfied:
        require_login_mfa(user, body.mfa_code, actor_ip=actor_ip)
    audit_auth_event(
        action="passkey_login",
        user_id=user.id,
        actor_ip=actor_ip,
        metadata={"user_verified": uv_satisfied},
    )
    return _issue_token_pair(user, request=request, response=response)
