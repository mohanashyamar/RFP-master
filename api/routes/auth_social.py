"""Social sign-in routes for Google, Microsoft, GitHub, and Apple."""

from __future__ import annotations

import os
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from api.errors import ErrorCode, problem_detail
from api.openapi_responses import RESPONSE_401
from api.routes.auth import TokenResponse, _ensure_identity_ready, _issue_token_pair
from api.services.social_login import SocialLoginError, resolve_social_user
from local_rag.db.social_login_store import consume_social_login_attempt, create_social_login_attempt
from local_rag.logger import log
from local_rag.security.oidc_client import new_pkce_verifier, new_sso_nonce, pkce_s256_challenge
from local_rag.security.social_oidc import (
    build_social_authorization_url,
    create_social_exchange_token,
    create_social_state_token,
    parse_social_exchange_token,
    parse_social_state_token,
    resolve_social_identity,
)
from local_rag.security.social_providers import SOCIAL_PROVIDERS, list_social_providers, social_provider_config
from local_rag.security.user_store import get_user_by_id

router = APIRouter(prefix="/api/auth/social", tags=["auth", "social"])

_ERROR_CODES = frozenset({"failed", "unverified_email", "account_exists", "force_sso"})


class SocialExchangeRequest(BaseModel):
    exchange_token: str = Field(min_length=10)
    mfa_code: str | None = None


def _public_ui_url() -> str:
    base = os.getenv("SMARTD_PUBLIC_UI_URL", "").strip().rstrip("/")
    return base or "http://localhost:3000"


def _error_redirect(code: str) -> RedirectResponse:
    safe = code if code in _ERROR_CODES else "failed"
    return RedirectResponse(url=f"{_public_ui_url()}/login?social_error={quote(safe)}", status_code=302)


def _success_redirect(exchange: str) -> RedirectResponse:
    return RedirectResponse(
        url=f"{_public_ui_url()}/login/social/callback#exchange={quote(exchange)}",
        status_code=302,
    )


@router.get("/providers")
def social_providers() -> dict[str, object]:
    return {"providers": list_social_providers()}


@router.get("/{provider}/authorize")
def social_authorize(provider: str) -> RedirectResponse:
    _ensure_identity_ready()
    name = (provider or "").strip().lower()
    if name not in SOCIAL_PROVIDERS:
        raise HTTPException(status_code=404, detail="Unknown sign-in provider.")
    config = social_provider_config(name)
    if config is None:
        raise HTTPException(status_code=404, detail="This sign-in provider is not configured.")
    nonce = new_sso_nonce()
    verifier = new_pkce_verifier()
    state = create_social_state_token(provider=name, nonce=nonce)
    try:
        create_social_login_attempt(
            state=state,
            provider=name,
            nonce=nonce,
            code_verifier=verifier,
        )
        url = build_social_authorization_url(
            config,
            state=state,
            nonce=nonce,
            code_challenge=pkce_s256_challenge(verifier),
        )
    except (ValueError, RuntimeError) as exc:
        log.warning("[security] Social authorize failed provider=%s: %s", name, exc)
        raise HTTPException(status_code=400, detail="Social sign-in could not start.") from exc
    return RedirectResponse(url=url, status_code=302)


def _finish_social_callback(*, code: str, state: str) -> RedirectResponse:
    provider, state_nonce = parse_social_state_token(state)
    attempt = consume_social_login_attempt(state)
    if attempt.provider != provider or attempt.nonce != state_nonce:
        raise ValueError("Invalid social login state.")
    identity = resolve_social_identity(
        provider,
        code=code,
        code_verifier=attempt.code_verifier,
        nonce=attempt.nonce,
    )
    user = resolve_social_user(
        provider=provider,
        subject=identity["subject"],
        email=identity["email"],
        email_verified=identity.get("email_verified") == "true",
        display_name=identity.get("display_name") or "",
    )
    exchange = create_social_exchange_token(user_id=user.id)
    return _success_redirect(exchange)


@router.api_route("/callback", methods=["GET", "POST"])
async def social_callback(request: Request) -> RedirectResponse:
    _ensure_identity_ready()
    if request.method == "POST":
        form = await request.form()
        code = str(form.get("code") or "")
        state = str(form.get("state") or "")
        error = str(form.get("error") or "")
    else:
        code = request.query_params.get("code") or ""
        state = request.query_params.get("state") or ""
        error = request.query_params.get("error") or ""
    if error:
        log.warning("[security] Social callback returned a provider error")
        return _error_redirect("failed")
    if not code or not state:
        return _error_redirect("failed")
    try:
        return _finish_social_callback(code=code, state=state)
    except SocialLoginError as exc:
        log.warning("[security] Social login rejected: %s", exc.code)
        return _error_redirect(exc.code)
    except ValueError as exc:
        detail = str(exc)
        log.warning("[security] Social callback failed: %s", detail)
        return _error_redirect("unverified_email" if detail == "unverified_email" else "failed")


@router.post("/exchange", responses=RESPONSE_401)
def social_exchange(body: SocialExchangeRequest) -> TokenResponse:
    _ensure_identity_ready()
    try:
        user_id = parse_social_exchange_token(body.exchange_token)
    except ValueError as exc:
        raise HTTPException(
            status_code=401,
            detail=problem_detail(code=ErrorCode.INVALID_CREDENTIALS, detail=str(exc)),
        ) from exc
    user = get_user_by_id(user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail=problem_detail(code=ErrorCode.INVALID_CREDENTIALS, detail="Account is inactive."),
        )
    from api.services.login_mfa import require_login_mfa

    require_login_mfa(user, body.mfa_code)
    log.info("Social login success user_id=%s", user.id)
    return _issue_token_pair(user)
