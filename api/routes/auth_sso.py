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
from local_rag.logger import log
from local_rag.security.oidc_client import (
    build_authorization_url,
    create_sso_exchange_token,
    create_sso_state_token,
    exchange_oidc_code,
    new_sso_nonce,
    parse_sso_exchange_token,
    parse_sso_state_token,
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


def _public_ui_url() -> str:
    base = os.getenv("SMARTD_PUBLIC_UI_URL", "").strip().rstrip("/")
    return base or "http://localhost:3000"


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
        state = create_sso_state_token(org_id=oid, nonce=nonce)
        try:
            url = build_authorization_url(row, state=state)
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return RedirectResponse(url=url, status_code=302)
    if row.provider == SSO_PROVIDER_SAML:
        state = create_saml_state_token(org_id=oid)
        try:
            url = build_saml_authorization_url(row, state=state)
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
        return RedirectResponse(
            url=f"{_public_ui_url()}/login?sso_error={quote(error)}",
            status_code=302,
        )
    if not code or not state:
        raise HTTPException(status_code=400, detail="Missing OIDC code or state.")
    try:
        org_id, _nonce = parse_sso_state_token(state)
        row = get_org_sso_config(org_id)
        if row is None or not row.enabled or row.provider != SSO_PROVIDER_OIDC:
            raise ValueError("SSO is not enabled for this organization.")
        token_payload = exchange_oidc_code(row, code=code)
        email = resolve_oidc_email(token_payload, row)
        user = get_user_by_email(email)
        if user is None or not user.is_active:
            raise ValueError("No active user account matches the SSO identity.")
        grants = get_user_org_grants(user.id)
        if not any(grant.org_id == org_id for grant in grants):
            raise ValueError("User is not a member of this organization.")
        exchange = create_sso_exchange_token(user_id=user.id, org_id=org_id)
        return RedirectResponse(
            url=f"{_public_ui_url()}/login/sso/callback?exchange={quote(exchange)}",
            status_code=302,
        )
    except ValueError as exc:
        log.warning("[security] SSO callback failed: %s", exc)
        return RedirectResponse(
            url=f"{_public_ui_url()}/login?sso_error={quote(str(exc))}",
            status_code=302,
        )


@router.post("/saml/acs", responses=RESPONSE_400)
async def saml_acs(request: Request) -> RedirectResponse:
    _ensure_identity_ready()
    form = await request.form()
    saml_response = str(form.get("SAMLResponse") or "").strip()
    relay_state = str(form.get("RelayState") or "").strip()
    if not saml_response or not relay_state:
        raise HTTPException(status_code=400, detail="Missing SAMLResponse or RelayState.")
    try:
        org_id, _nonce = parse_sso_state_token(relay_state)
        row = get_org_sso_config(org_id)
        if row is None or not row.enabled or row.provider != SSO_PROVIDER_SAML:
            raise ValueError("SAML SSO is not enabled for this organization.")
        email = parse_saml_response(saml_response, row)
        user = get_user_by_email(email)
        if user is None or not user.is_active:
            raise ValueError("No active user account matches the SSO identity.")
        grants = get_user_org_grants(user.id)
        if not any(grant.org_id == org_id for grant in grants):
            raise ValueError("User is not a member of this organization.")
        exchange = create_sso_exchange_token(user_id=user.id, org_id=org_id)
        return RedirectResponse(
            url=f"{_public_ui_url()}/login/sso/callback?exchange={quote(exchange)}",
            status_code=302,
        )
    except ValueError as exc:
        log.warning("[security] SAML ACS failed: %s", exc)
        return RedirectResponse(
            url=f"{_public_ui_url()}/login?sso_error={quote(str(exc))}",
            status_code=302,
        )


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
    from local_rag.db.audit import audit_login

    audit_login(user_id=user.id, org_id=org_id, actor_ip="sso")
    log.info("SSO login success user_id=%s org=%s", user.id, org_id)
    return _issue_token_pair(user, explicit_org_id=org_id)
