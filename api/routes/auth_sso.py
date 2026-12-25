"""OIDC and SAML enterprise SSO login routes."""

from __future__ import annotations

import os
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from api.errors import ErrorCode, problem_detail
from api.openapi_responses import RESPONSE_400, RESPONSE_401, RESPONSE_404, merge_responses
from api.routes.auth import TokenResponse, _ensure_identity_ready, _issue_token_pair
from local_rag.db.org_sso_config_store import get_org_sso_config, parse_json_str_list
from local_rag.db.org_sso_config_types import SSO_PROVIDER_OIDC, SSO_PROVIDER_SAML
from local_rag.db.sso_login_store import SsoAttemptError, consume_sso_login_attempt, create_sso_login_attempt
from local_rag.db.user_identity_store import (
    consume_exchange_token_jti,
    get_user_identity_by_issuer_subject,
    link_user_identity,
)
from local_rag.logger import log
from local_rag.security.oidc_client import (
    build_authorization_url,
    create_sso_exchange_token,
    create_sso_state_token,
    exchange_oidc_code,
    new_pkce_verifier,
    new_sso_nonce,
    parse_sso_exchange_token_claims,
    parse_sso_state_token,
    pkce_s256_challenge,
    resolve_oidc_identity,
)
from local_rag.security.safe_redirect import sanitize_return_to
from local_rag.security.saml_client import (
    build_saml_authorization_url,
    create_saml_state_token,
    parse_saml_response_identity,
)
from local_rag.security.sso_policy import org_sso_enabled
from local_rag.security.user_store import (
    OrgGrant,
    create_user_without_password,
    get_user_by_email,
    get_user_by_id,
    get_user_org_grants,
)

router = APIRouter(prefix="/api/auth/sso", tags=["auth", "sso"])

_SSO_ERROR_CODES = frozenset({
    "1",
    "sso_failed",
    "cancelled",
    "state_expired",
    "state_invalid",
    "sso_not_member",
    "sso_domain_not_allowed",
    "sso_email_unverified",
    "sso_inactive",
})
_CANCELLED_IDP_ERRORS = frozenset({"access_denied", "consent_required"})


class SsoLoginRejectedError(ValueError):
    """Typed SSO rejection with a UI-safe error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class SsoExchangeRequest(BaseModel):
    exchange_token: str = Field(min_length=10)
    mfa_code: str | None = None


def _public_ui_url() -> str:
    base = os.getenv("SMARTD_PUBLIC_UI_URL", "").strip().rstrip("/")
    return base or "http://localhost:3000"


def _sso_error_redirect(org_id: str = "", *, code: str = "sso_failed") -> RedirectResponse:
    safe_code = code if code in _SSO_ERROR_CODES else "sso_failed"
    query = f"sso_error={quote(safe_code)}"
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


def _sso_success_redirect(
    exchange: str,
    *,
    org_id: str,
    return_to: str | None = None,
) -> RedirectResponse:
    fragment = f"exchange={quote(exchange)}&org={quote(org_id)}"
    if return_to:
        fragment += f"&next={quote(return_to, safe='')}"
    return RedirectResponse(
        url=f"{_public_ui_url()}/login/sso/callback#{fragment}",
        status_code=302,
    )


def _require_consumed_attempt(state: str, *, provider: str):
    try:
        org_id, state_nonce = parse_sso_state_token(state)
    except ValueError as exc:
        if str(exc) == "state_expired":
            raise SsoAttemptError("state_expired", "SSO login session expired.") from exc
        raise SsoAttemptError("state_invalid", "Invalid SSO state.") from exc
    attempt = consume_sso_login_attempt(state)
    if attempt.org_id != org_id or attempt.provider != provider or attempt.nonce != state_nonce:
        raise SsoAttemptError("state_invalid", "Invalid SSO state.")
    return attempt


def _resolve_sso_user(
    *,
    org_id: str,
    row: Any,
    issuer: str,
    subject: str,
    email: str | None,
    email_verified: bool | None,
):
    """Resolve user by stable (issuer, subject); link once by verified email or JIT if allowed."""
    linked = get_user_identity_by_issuer_subject(issuer, subject)
    if linked is not None:
        if linked.org_id != org_id:
            raise SsoLoginRejectedError(
                "sso_not_member",
                "SSO identity is bound to a different organization.",
            )
        user = get_user_by_id(linked.user_id)
        if user is None or not user.is_active:
            raise SsoLoginRejectedError("sso_inactive", "No active user account matches the SSO identity.")
        grants = get_user_org_grants(user.id)
        if not any(grant.org_id == org_id for grant in grants):
            raise SsoLoginRejectedError("sso_not_member", "User is not a member of this organization.")
        return user

    normalized_email = (email or "").strip().lower()
    if not normalized_email or "@" not in normalized_email:
        raise SsoLoginRejectedError(
            "sso_email_unverified",
            "SSO identity is not linked and did not provide an email address.",
        )
    if email_verified is False:
        raise SsoLoginRejectedError(
            "sso_email_unverified",
            "SSO email address is not verified by the identity provider.",
        )

    existing = get_user_by_email(normalized_email)
    if existing is not None:
        if not existing.is_active:
            raise SsoLoginRejectedError("sso_inactive", "No active user account matches the SSO identity.")
        grants = get_user_org_grants(existing.id)
        if not any(grant.org_id == org_id for grant in grants):
            raise SsoLoginRejectedError("sso_not_member", "User is not a member of this organization.")
        link_user_identity(
            user_id=existing.id,
            org_id=org_id,
            issuer=issuer,
            subject=subject,
            email_at_link=normalized_email,
        )
        return existing

    # Just-in-time provisioning: default off, strictly gated to configured allowed domains
    if getattr(row, "jit_enabled", False):
        allowed_domains = parse_json_str_list(getattr(row, "jit_allowed_domains_json", None))
        email_domain = normalized_email.split("@", 1)[-1].lower()
        if not allowed_domains or email_domain not in {d.lower() for d in allowed_domains}:
            raise SsoLoginRejectedError(
                "sso_domain_not_allowed",
                "Email domain is not allowed for just-in-time SSO provisioning.",
            )
        default_role = str(getattr(row, "jit_default_role", None) or "member").strip() or "member"
        created = create_user_without_password(
            normalized_email,
            org_ids=[OrgGrant(org_id=org_id, role=default_role)],
        )
        link_user_identity(
            user_id=created.id,
            org_id=org_id,
            issuer=issuer,
            subject=subject,
            email_at_link=normalized_email,
        )
        return created

    raise SsoLoginRejectedError("sso_not_member", "No active user account matches the SSO identity.")


@router.get("/{org_id}/status")
def sso_status(org_id: str) -> dict[str, Any]:
    oid = str(org_id or "").strip().lower()
    return {"org_id": oid, "enabled": org_sso_enabled(oid)}


@router.get("/{org_id}/authorize", responses=merge_responses(RESPONSE_400, RESPONSE_404))
def sso_authorize(org_id: str, next: str | None = None) -> RedirectResponse:
    _ensure_identity_ready()
    oid = str(org_id or "").strip().lower()
    row = get_org_sso_config(oid)
    if row is None or not row.enabled:
        raise HTTPException(status_code=404, detail="SSO is not enabled for this organization.")
    return_to = sanitize_return_to(next)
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
                return_to=return_to,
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
                return_to=return_to,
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
        cleaned_err = error.strip().lower()
        log.warning("[security] SSO callback returned an identity-provider error: %s", cleaned_err)
        err_code = "cancelled" if cleaned_err in _CANCELLED_IDP_ERRORS else "sso_failed"
        return _sso_error_redirect(_org_from_sso_state(state or ""), code=err_code)
    if not code or not state:
        return _sso_error_redirect(_org_from_sso_state(state or ""), code="sso_failed")
    try:
        attempt = _require_consumed_attempt(state, provider=SSO_PROVIDER_OIDC)
        row = get_org_sso_config(attempt.org_id)
        if row is None or not row.enabled or row.provider != SSO_PROVIDER_OIDC:
            raise ValueError("SSO is not enabled for this organization.")
        if not attempt.code_verifier:
            raise ValueError("OIDC PKCE verifier is required.")
        token_payload = exchange_oidc_code(row, code=code, code_verifier=attempt.code_verifier)
        identity = resolve_oidc_identity(token_payload, row, nonce=attempt.nonce)
        user = _resolve_sso_user(
            org_id=attempt.org_id,
            row=row,
            issuer=identity.issuer,
            subject=identity.subject,
            email=identity.email,
            email_verified=identity.email_verified,
        )
        exchange = create_sso_exchange_token(user_id=user.id, org_id=attempt.org_id)
        return _sso_success_redirect(exchange, org_id=attempt.org_id, return_to=attempt.return_to)
    except (SsoAttemptError, SsoLoginRejectedError) as exc:
        log.warning("[security] SSO callback rejected code=%s: %s", exc.code, exc)
        return _sso_error_redirect(_org_from_sso_state(state or ""), code=exc.code)
    except ValueError as exc:
        log.warning("[security] SSO callback failed: %s", exc)
        return _sso_error_redirect(_org_from_sso_state(state or ""), code="sso_failed")


@router.post("/saml/acs", responses=RESPONSE_400)
async def saml_acs(request: Request) -> RedirectResponse:
    _ensure_identity_ready()
    form = await request.form()
    saml_response = str(form.get("SAMLResponse") or "").strip()
    relay_state = str(form.get("RelayState") or "").strip()
    if not saml_response or not relay_state:
        return _sso_error_redirect(_org_from_sso_state(relay_state), code="sso_failed")
    try:
        attempt = _require_consumed_attempt(relay_state, provider=SSO_PROVIDER_SAML)
        row = get_org_sso_config(attempt.org_id)
        if row is None or not row.enabled or row.provider != SSO_PROVIDER_SAML:
            raise ValueError("SAML SSO is not enabled for this organization.")
        if not attempt.saml_request_id:
            raise ValueError("SAML request id is missing.")
        identity = parse_saml_response_identity(saml_response, row, request_id=attempt.saml_request_id)
        user = _resolve_sso_user(
            org_id=attempt.org_id,
            row=row,
            issuer=identity.issuer,
            subject=identity.subject,
            email=identity.email,
            email_verified=True,
        )
        exchange = create_sso_exchange_token(user_id=user.id, org_id=attempt.org_id)
        return _sso_success_redirect(exchange, org_id=attempt.org_id, return_to=attempt.return_to)
    except (SsoAttemptError, SsoLoginRejectedError) as exc:
        log.warning("[security] SAML ACS rejected code=%s: %s", exc.code, exc)
        return _sso_error_redirect(_org_from_sso_state(relay_state), code=exc.code)
    except ValueError as exc:
        log.warning("[security] SAML ACS failed: %s", exc)
        return _sso_error_redirect(_org_from_sso_state(relay_state), code="sso_failed")


@router.post("/exchange", responses=RESPONSE_401)
def sso_exchange(request: Request, response: Response, body: SsoExchangeRequest) -> TokenResponse:
    _ensure_identity_ready()
    try:
        user_id, org_id, jti, expires_at = parse_sso_exchange_token_claims(body.exchange_token)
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
    grants = get_user_org_grants(user.id)
    if not any(grant.org_id == org_id for grant in grants):
        raise HTTPException(
            status_code=401,
            detail=problem_detail(code=ErrorCode.INVALID_CREDENTIALS, detail="Organization grant missing."),
        )
    from api.services.login_mfa import require_login_mfa
    from local_rag.db.audit import audit_login

    require_login_mfa(user, body.mfa_code, explicit_org_id=org_id)
    if not consume_exchange_token_jti(jti=jti, kind="sso", expires_at=expires_at):
        raise HTTPException(
            status_code=401,
            detail=problem_detail(code=ErrorCode.INVALID_CREDENTIALS, detail="SSO sign-in token has already been used. Start sign-in again."),
        )
    audit_login(user_id=user.id, org_id=org_id, actor_ip="sso")
    log.info("SSO login success user_id=%s org=%s", user.id, org_id)
    return _issue_token_pair(user, explicit_org_id=org_id, request=request, response=response)
