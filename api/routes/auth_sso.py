"""OIDC SSO login routes."""

from __future__ import annotations

import os
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from api.errors import ErrorCode, problem_detail
from api.openapi_responses import RESPONSE_400, RESPONSE_401, RESPONSE_404, merge_responses
from api.routes.auth import TokenResponse, _ensure_identity_ready, _issue_token_pair
from local_rag.db.org_sso_config_store import get_org_sso_config
from local_rag.db.org_sso_config_types import SSO_PROVIDER_OIDC, SSO_PROVIDER_SAML
from local_rag.db.sso_login_store import consume_sso_login_attempt, create_sso_login_attempt
from local_rag.logger import log
from local_rag.security.oidc_client import (
    build_authorization_url,
    create_sso_exchange_token,
    create_sso_state_token,
    exchange_oidc_code,
    new_pkce_verifier,
    new_sso_nonce,
    parse_sso_exchange_token,
    parse_sso_state_token,
    pkce_s256_challenge,
    resolve_oidc_email,
)
from local_rag.security.saml_client import (
    build_saml_authorization_url,
    create_saml_state_token,
    parse_saml_response,
)
from local_rag.security.sso_policy import org_sso_enabled
from local_rag.security.user_store import get_user_by_email, get_user_org_grants

router = APIRouter(prefix="/api/auth/sso", tags=["auth", "sso"])


class SsoExchangeRequest(BaseModel):
    exchange_token: str = Field(min_length=10)
    mfa_code: str | None = None


def _public_ui_url() -> str:
    base = os.getenv("SMARTD_PUBLIC_UI_URL", "").strip().rstrip("/")
    return base or "http://localhost:3000"


def _sso_error_redirect(org_id: str = "") -> RedirectResponse:
    query = "sso_error=1"
    trimmed = (org_id or "").strip()
    if trimmed:
        query += f"&org={quote(trimmed)}"
    return RedirectResponse(url=f"{_public_ui_url()}/login?{query}", status_code=302)


def _org_from_sso_state(state: str) -> str:
    try:
        org_id, _nonce = parse_sso_state_token(state)
    except ValueError:
        return ""
    return org_id


def _sso_success_redirect(exchange: str) -> RedirectResponse:
    return RedirectResponse(
        url=f"{_public_ui_url()}/login/sso/callback#exchange={quote(exchange)}",
        status_code=302,
    )


def _require_consumed_attempt(state: str, *, provider: str):
    org_id, state_nonce = parse_sso_state_token(state)
    attempt = consume_sso_login_attempt(state)
    if attempt.org_id != org_id or attempt.provider != provider or attempt.nonce != state_nonce:
        raise ValueError("Invalid SSO state.")
    return attempt


@router.get("/{org_id}/status")
def sso_status(org_id: str) -> dict[str, Any]:
    oid = str(org_id or "").strip().lower()
    return {"org_id": oid, "enabled": org_sso_enabled(oid)}


@router.get("/{org_id}/authorize", responses=merge_responses(RESPONSE_400, RESPONSE_404))
def sso_authorize(org_id: str) -> RedirectResponse:
    _ensure_identity_ready()
    oid = str(org_id or "").strip().lower()
    row = get_org_sso_config(oid)
    if row is None or not row.enabled:
        raise HTTPException(status_code=404, detail="SSO is not enabled for this organization.")
    if row.provider == SSO_PROVIDER_OIDC:
        nonce = new_sso_nonce()
        verifier = new_pkce_verifier()
        state = create_sso_state_token(org_id=oid, nonce=nonce)
        try:
            create_sso_login_attempt(
                state=state,
                org_id=oid,
                provider=SSO_PROVIDER_OIDC,
                nonce=nonce,
                code_verifier=verifier,
            )
            url = build_authorization_url(
                row,
                state=state,
                nonce=nonce,
                code_challenge=pkce_s256_challenge(verifier),
            )
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return RedirectResponse(url=url, status_code=302)
    if row.provider == SSO_PROVIDER_SAML:
        state = create_saml_state_token(org_id=oid)
        try:
            _org_id, nonce = parse_sso_state_token(state)
            url, request_id = build_saml_authorization_url(row, state=state)
            create_sso_login_attempt(
                state=state,
                org_id=oid,
                provider=SSO_PROVIDER_SAML,
                nonce=nonce,
                saml_request_id=request_id,
            )
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return RedirectResponse(url=url, status_code=302)
    raise HTTPException(status_code=400, detail=f"Unsupported SSO provider: {row.provider}")


@router.get("/callback", responses=RESPONSE_400)
def sso_callback(
    request: Request,
    code: Annotated[str | None, Query()] = None,
    state: Annotated[str | None, Query()] = None,
    error: Annotated[str | None, Query()] = None,
) -> RedirectResponse:
    _ensure_identity_ready()
    if error:
        log.warning("[security] SSO callback returned an identity-provider error")
        return _sso_error_redirect(_org_from_sso_state(state or ""))
    if not code or not state:
        return _sso_error_redirect(_org_from_sso_state(state or ""))
    try:
        attempt = _require_consumed_attempt(state, provider=SSO_PROVIDER_OIDC)
        row = get_org_sso_config(attempt.org_id)
        if row is None or not row.enabled or row.provider != SSO_PROVIDER_OIDC:
            raise ValueError("SSO is not enabled for this organization.")
        if not attempt.code_verifier:
            raise ValueError("OIDC PKCE verifier is required.")
        token_payload = exchange_oidc_code(row, code=code, code_verifier=attempt.code_verifier)
        email = resolve_oidc_email(token_payload, row, nonce=attempt.nonce)
        user = get_user_by_email(email)
        if user is None or not user.is_active:
            raise ValueError("No active user account matches the SSO identity.")
        grants = get_user_org_grants(user.id)
        if not any(grant.org_id == attempt.org_id for grant in grants):
            raise ValueError("User is not a member of this organization.")
        exchange = create_sso_exchange_token(user_id=user.id, org_id=attempt.org_id)
        return _sso_success_redirect(exchange)
    except ValueError as exc:
        log.warning("[security] SSO callback failed: %s", exc)
        return _sso_error_redirect(_org_from_sso_state(state or ""))


@router.post("/saml/acs", responses=RESPONSE_400)
async def saml_acs(request: Request) -> RedirectResponse:
    _ensure_identity_ready()
    form = await request.form()
    saml_response = str(form.get("SAMLResponse") or "").strip()
    relay_state = str(form.get("RelayState") or "").strip()
    if not saml_response or not relay_state:
        return _sso_error_redirect(_org_from_sso_state(relay_state))
    try:
        attempt = _require_consumed_attempt(relay_state, provider=SSO_PROVIDER_SAML)
        row = get_org_sso_config(attempt.org_id)
        if row is None or not row.enabled or row.provider != SSO_PROVIDER_SAML:
            raise ValueError("SAML SSO is not enabled for this organization.")
        if not attempt.saml_request_id:
            raise ValueError("SAML request id is missing.")
        email = parse_saml_response(saml_response, row, request_id=attempt.saml_request_id)
        user = get_user_by_email(email)
        if user is None or not user.is_active:
            raise ValueError("No active user account matches the SSO identity.")
        grants = get_user_org_grants(user.id)
        if not any(grant.org_id == attempt.org_id for grant in grants):
            raise ValueError("User is not a member of this organization.")
        exchange = create_sso_exchange_token(user_id=user.id, org_id=attempt.org_id)
        return _sso_success_redirect(exchange)
    except ValueError as exc:
        log.warning("[security] SAML ACS failed: %s", exc)
        return _sso_error_redirect(_org_from_sso_state(relay_state))


@router.post("/exchange", responses=RESPONSE_401)
def sso_exchange(body: SsoExchangeRequest) -> TokenResponse:
    _ensure_identity_ready()
    try:
        user_id, org_id = parse_sso_exchange_token(body.exchange_token)
    except ValueError as exc:
        raise HTTPException(
            status_code=401,
            detail=problem_detail(code=ErrorCode.INVALID_CREDENTIALS, detail=str(exc)),
        ) from exc
    from local_rag.security.user_store import get_user_by_id

    user = get_user_by_id(user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail=problem_detail(code=ErrorCode.INVALID_CREDENTIALS, detail="Account is inactive."),
        )
    grants = get_user_org_grants(user.id)
    if not any(grant.org_id == org_id for grant in grants):
        raise HTTPException(
            status_code=401,
            detail=problem_detail(code=ErrorCode.INVALID_CREDENTIALS, detail="Organization grant missing."),
        )
    from api.services.login_mfa import require_login_mfa
    from local_rag.db.audit import audit_login

    require_login_mfa(user, body.mfa_code, explicit_org_id=org_id)
    audit_login(user_id=user.id, org_id=org_id, actor_ip="sso")
    log.info("SSO login success user_id=%s org=%s", user.id, org_id)
    return _issue_token_pair(user, explicit_org_id=org_id)
