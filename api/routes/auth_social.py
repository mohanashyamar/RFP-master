"""Social sign-in routes for Google, Microsoft, GitHub, and Apple."""

from __future__ import annotations

import os
from typing import Annotated, Any, Literal
from urllib.parse import quote

from api.deps.client_ip import resolve_client_ip
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from api.deps.auth import AuthenticatedUser, require_authenticated_user
from api.errors import ErrorCode, problem_detail
from api.openapi_responses import RESPONSE_401
from api.routes.auth import TokenResponse, _ensure_identity_ready, _issue_token_pair
from api.routes.auth_self_service import CURRENT_TERMS_VERSION
from api.services.personal_workspace_service import is_self_signup_enabled
from api.services.social_linking import (
    confirm_social_email_otp,
    confirm_social_link,
    list_linked_providers,
    preview_pending_email_verify,
    preview_pending_link,
    send_social_email_otp,
    start_pending_email_verify,
    start_pending_link,
    unlink_provider,
)
from api.services.social_login import SocialLoginError, resolve_social_user
from local_rag.db.org_invitation_store import get_invitation_by_token, invitation_is_open
from local_rag.db.social_login_store import (
    SocialAttemptError,
    consume_social_login_attempt,
    create_social_login_attempt,
    get_social_identity,
)
from local_rag.db.user_identity_store import consume_exchange_token_jti
from local_rag.logger import log
from local_rag.security.oidc_client import new_pkce_verifier, new_sso_nonce, pkce_s256_challenge
from local_rag.security.safe_redirect import sanitize_return_to
from local_rag.security.social_oidc import (
    build_social_authorization_url,
    create_social_exchange_token,
    create_social_state_token,
    parse_social_exchange_token_claims,
    parse_social_state_details,
    resolve_social_identity,
)
from local_rag.security.social_providers import SOCIAL_PROVIDERS, list_social_providers, social_provider_config
from local_rag.security.sso_policy import org_force_sso
from local_rag.security.user_store import get_user_by_email, get_user_by_id, get_user_org_grants

router = APIRouter(prefix="/api/auth/social", tags=["auth", "social"])

_ERROR_CODES = frozenset({
    "failed",
    "cancelled",
    "state_expired",
    "state_invalid",
    "unverified_email",
    "account_exists",
    "account_not_found",
    "signup_disabled",
    "terms_required",
    "force_sso",
})
_CANCELLED_PROVIDER_ERRORS = frozenset({"access_denied", "user_cancelled_authorize", "consent_required"})


class SocialExchangeRequest(BaseModel):
    exchange_token: str = Field(min_length=10)
    mfa_code: str | None = None


class PendingTokenRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)


class SocialLinkConfirmRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    password: str = Field(min_length=1, max_length=256)
    mfa_code: str | None = None


class SocialEmailSendRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    email: str = Field(min_length=3, max_length=320)


class SocialEmailConfirmRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    email: str = Field(min_length=3, max_length=320)
    code: str = Field(min_length=6, max_length=12)


def _public_ui_url() -> str:
    base = os.getenv("SMARTD_PUBLIC_UI_URL", "").strip().rstrip("/")
    return base or "http://localhost:3000"


def _error_redirect(code: str, *, provider: str | None = None) -> RedirectResponse:
    safe = code if code in _ERROR_CODES else "failed"
    safe_provider = (provider or "").strip().lower()
    if safe_provider not in SOCIAL_PROVIDERS:
        safe_provider = ""
    if safe == "account_not_found":
        target = "/signup" if is_self_signup_enabled() else "/login"
        query = f"social_error={quote(safe)}"
        if safe_provider:
            query += f"&provider={quote(safe_provider)}"
        return RedirectResponse(url=f"{_public_ui_url()}{target}?{query}", status_code=302)
    if safe == "terms_required":
        return RedirectResponse(url=f"{_public_ui_url()}/signup?social_error={quote(safe)}", status_code=302)
    return RedirectResponse(url=f"{_public_ui_url()}/login?social_error={quote(safe)}", status_code=302)


def _success_redirect(exchange: str, *, return_to: str | None = None) -> RedirectResponse:
    fragment = f"exchange={quote(exchange)}"
    if return_to:
        fragment += f"&next={quote(return_to, safe='')}"
    return RedirectResponse(
        url=f"{_public_ui_url()}/login/social/callback#{fragment}",
        status_code=302,
    )


def _pending_redirect(path: str, token: str) -> RedirectResponse:
    return RedirectResponse(
        url=f"{_public_ui_url()}{path}#token={quote(token)}",
        status_code=302,
    )


@router.get("/providers")
def social_providers() -> dict[str, object]:
    return {"providers": list_social_providers()}


@router.get("/{provider}/authorize")
def social_authorize(
    provider: str,
    invite: str | None = None,
    next: str | None = None,
    intent: Literal["login", "signup"] = "login",
    accept_terms: bool = False,
    terms_version: str | None = None,
) -> RedirectResponse:
    _ensure_identity_ready()
    name = (provider or "").strip().lower()
    if name not in SOCIAL_PROVIDERS:
        raise HTTPException(status_code=404, detail="Unknown sign-in provider.")
    config = social_provider_config(name)
    if config is None:
        raise HTTPException(status_code=404, detail="This sign-in provider is not configured.")
    invite_id: str | None = None
    cleaned_invite = (invite or "").strip()
    if cleaned_invite:
        inv = get_invitation_by_token(cleaned_invite)
        if inv is not None and invitation_is_open(inv):
            invite_id = inv.id
    if intent == "signup":
        if invite_id is None and not is_self_signup_enabled():
            return _error_redirect("signup_disabled")
        if not accept_terms:
            return _error_redirect("terms_required")
    bound_terms_version = (
        ((terms_version or "").strip() or CURRENT_TERMS_VERSION)
        if intent == "signup" and accept_terms
        else None
    )
    return_to = sanitize_return_to(next)
    nonce = new_sso_nonce()
    verifier = new_pkce_verifier()
    state = create_social_state_token(
        provider=name,
        nonce=nonce,
        invite_id=invite_id,
        intent=intent,
        terms_version=bound_terms_version,
    )
    try:
        create_social_login_attempt(
            state=state,
            provider=name,
            nonce=nonce,
            code_verifier=verifier,
            return_to=return_to,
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


def _try_existing_linked_user(*, provider: str, subject: str):
    linked = get_social_identity(provider, subject)
    if linked is None:
        return None
    user = get_user_by_id(linked.user_id)
    if user is None or not user.is_active:
        raise SocialLoginError("failed")
    if not user.is_platform_admin:
        for grant in get_user_org_grants(user.id):
            if org_force_sso(grant.org_id):
                raise SocialLoginError("force_sso")
    return user


def _finish_social_callback(*, code: str, state: str) -> RedirectResponse:
    state_claims = parse_social_state_details(state)
    provider = state_claims.provider
    state_nonce = state_claims.nonce
    invite_id = state_claims.invite_id
    intent = state_claims.intent
    terms_version = state_claims.terms_version

    attempt = consume_social_login_attempt(state)
    if attempt.provider != provider or attempt.nonce != state_nonce:
        raise SocialAttemptError("state_invalid", "Invalid social login state.")
    identity = resolve_social_identity(
        provider,
        code=code,
        code_verifier=attempt.code_verifier,
        nonce=attempt.nonce,
    )
    email = identity.get("email") or ""
    email_verified = identity.get("email_verified") == "true"
    display_name = identity.get("display_name") or ""
    subject = identity["subject"]

    if not email_verified or "@" not in email:
        existing_linked = _try_existing_linked_user(provider=provider, subject=subject)
        if existing_linked is not None:
            exchange = create_social_exchange_token(user_id=existing_linked.id)
            return _success_redirect(exchange, return_to=attempt.return_to)
        token = start_pending_email_verify(
            provider=provider,
            subject=subject,
            suggested_email=email,
            display_name=display_name,
            invite_id=invite_id,
            return_to=attempt.return_to,
            intent=intent,
            terms_version=terms_version,
        )
        return _pending_redirect("/login/social/verify-email", token)

    try:
        user = resolve_social_user(
            provider=provider,
            subject=subject,
            email=email,
            email_verified=True,
            display_name=display_name,
            invitation_id=invite_id,
            intent=intent,
            terms_version=terms_version,
        )
    except SocialLoginError as exc:
        if exc.code == "account_exists":
            existing = get_user_by_email(email)
            if existing is not None and existing.is_active and existing.password_login_enabled:
                token = start_pending_link(
                    provider=provider,
                    subject=subject,
                    email=email,
                    display_name=display_name,
                    target_user_id=existing.id,
                    invite_id=invite_id,
                    return_to=attempt.return_to,
                )
                return _pending_redirect("/login/social/link", token)
        if exc.code == "account_not_found":
            log.warning("[security] Social login blocked (account_not_found) provider=%s", provider)
            return _error_redirect(exc.code, provider=provider)
        raise

    exchange = create_social_exchange_token(user_id=user.id)
    return _success_redirect(exchange, return_to=attempt.return_to)


@router.get("/callback", operation_id="social_callback_get")
async def social_callback_get(request: Request) -> RedirectResponse:
    return await _handle_social_callback(request)


@router.post("/callback", operation_id="social_callback_post")
async def social_callback_post(request: Request) -> RedirectResponse:
    return await _handle_social_callback(request)


async def _handle_social_callback(request: Request) -> RedirectResponse:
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
        cleaned_err = error.strip().lower()
        log.warning("[security] Social callback returned a provider error: %s", cleaned_err)
        if cleaned_err in _CANCELLED_PROVIDER_ERRORS:
            return _error_redirect("cancelled")
        return _error_redirect("failed")
    if not code or not state:
        return _error_redirect("failed")
    try:
        return _finish_social_callback(code=code, state=state)
    except SocialAttemptError as exc:
        log.warning("[security] Social state rejected: %s", exc.code)
        return _error_redirect(exc.code)
    except SocialLoginError as exc:
        log.warning("[security] Social login rejected: %s", exc.code)
        return _error_redirect(exc.code)
    except ValueError as exc:
        detail = str(exc)
        log.warning("[security] Social callback failed: %s", detail)
        if detail in _ERROR_CODES:
            return _error_redirect(detail)
        if "invalid social login state" in detail.lower() or "invalid sso token" in detail.lower():
            return _error_redirect("state_invalid")
        return _error_redirect("failed")


@router.post("/exchange", responses=RESPONSE_401)
def social_exchange(request: Request, response: Response, body: SocialExchangeRequest) -> TokenResponse:
    _ensure_identity_ready()
    try:
        user_id, jti, expires_at = parse_social_exchange_token_claims(body.exchange_token)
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
    if not consume_exchange_token_jti(jti=jti, kind="social", expires_at=expires_at):
        raise HTTPException(
            status_code=401,
            detail=problem_detail(code=ErrorCode.INVALID_CREDENTIALS, detail="Sign-in token has already been used. Start sign-in again."),
        )
    from local_rag.db.audit import audit_auth_event

    audit_auth_event(action="social_login", user_id=user.id, actor_ip=resolve_client_ip(request))
    log.info("Social login success user_id=%s", user.id)
    return _issue_token_pair(user, request=request, response=response)


@router.post("/link/preview")
def social_link_preview(body: PendingTokenRequest) -> dict[str, Any]:
    _ensure_identity_ready()
    return preview_pending_link(body.token)


@router.post("/link/confirm", responses=RESPONSE_401)
def social_link_confirm(body: SocialLinkConfirmRequest, request: Request, response: Response) -> dict[str, Any]:
    _ensure_identity_ready()
    user, return_to = confirm_social_link(
        token=body.token,
        password=body.password,
        mfa_code=body.mfa_code,
        request=request,
    )
    from local_rag.db.audit import audit_auth_event

    from api.services.auth_security_alerts import send_social_link_alert_email

    actor_ip = resolve_client_ip(request)
    audit_auth_event(action="social_link", user_id=user.id, actor_ip=actor_ip)
    send_social_link_alert_email(to_email=user.email, provider_label="Social provider", action="linked", display_name=user.display_name, ip_address=actor_ip)
    tokens = _issue_token_pair(user, request=request, response=response)
    return {
        **tokens.model_dump(),
        "return_to": return_to,
    }


@router.post("/verify-email/preview")
def social_verify_email_preview(body: PendingTokenRequest) -> dict[str, Any]:
    _ensure_identity_ready()
    return preview_pending_email_verify(body.token)


@router.post("/verify-email/send")
def social_verify_email_send(body: SocialEmailSendRequest, request: Request) -> dict[str, Any]:
    _ensure_identity_ready()
    return send_social_email_otp(token=body.token, email=body.email, request=request)


@router.post("/verify-email/confirm")
def social_verify_email_confirm(body: SocialEmailConfirmRequest, request: Request) -> dict[str, Any]:
    _ensure_identity_ready()
    return confirm_social_email_otp(
        token=body.token,
        email=body.email,
        code=body.code,
        request=request,
    )


@router.get("/links")
def social_list_links(
    auth: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, Any]:
    _ensure_identity_ready()
    user = get_user_by_id(auth.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is inactive.")
    return list_linked_providers(user)


@router.delete("/links/{provider}")
def social_delete_link(
    request: Request,
    provider: str,
    auth: Annotated[AuthenticatedUser, Depends(require_authenticated_user)],
) -> dict[str, Any]:
    from local_rag.db.audit import audit_auth_event

    _ensure_identity_ready()
    user = get_user_by_id(auth.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Account is inactive.")
    res = unlink_provider(user, provider)
    from api.services.auth_security_alerts import send_social_link_alert_email
    actor_ip = resolve_client_ip(request)
    audit_auth_event(action="social_unlink", user_id=user.id, actor_ip=actor_ip, metadata={"provider": provider})
    send_social_link_alert_email(to_email=user.email, provider_label=provider.strip().capitalize(), action="unlinked", display_name=user.display_name, ip_address=actor_ip)
    return res
