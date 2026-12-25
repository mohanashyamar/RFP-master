"""OAuth and OpenID Connect helpers for social sign-in."""

from __future__ import annotations

import os
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from local_rag.security.egress_policy import require_allowed_egress_url
from local_rag.security.oidc_client import (
    _decode_aux_token,
    _encode_aux_token,
    fetch_oidc_discovery,
    verify_oidc_id_token,
)
from local_rag.security.social_providers import SocialProviderConfig, social_provider_config

_GITHUB_AUTHORIZE = "https://github.com/login/oauth/authorize"
_GITHUB_TOKEN = "https://github.com/login/oauth/access_token"
_GITHUB_USER = "https://api.github.com/user"
_GITHUB_EMAILS = "https://api.github.com/user/emails"
_MICROSOFT_GRAPH_ME = "https://graph.microsoft.com/v1.0/me"
_APPLE_AUDIENCE = "https://appleid.apple.com"

SOCIAL_INTENT_LOGIN = "login"
SOCIAL_INTENT_SIGNUP = "signup"
VALID_SOCIAL_INTENTS = frozenset({SOCIAL_INTENT_LOGIN, SOCIAL_INTENT_SIGNUP})


@dataclass(frozen=True)
class SocialStateClaims:
    provider: str
    nonce: str
    invite_id: str | None = None
    intent: str = SOCIAL_INTENT_LOGIN
    terms_version: str | None = None


def social_redirect_uri() -> str:
    base = os.getenv("SMARTD_PUBLIC_API_URL", "").strip().rstrip("/")
    if not base:
        raise RuntimeError("SMARTD_PUBLIC_API_URL is required for social sign-in.")
    return f"{base}/api/auth/social/callback"


def create_social_state_token(
    *,
    provider: str,
    nonce: str,
    invite_id: str | None = None,
    intent: str = SOCIAL_INTENT_LOGIN,
    terms_version: str | None = None,
) -> str:
    normalized_intent = (intent or SOCIAL_INTENT_LOGIN).strip().lower()
    if normalized_intent not in VALID_SOCIAL_INTENTS:
        raise ValueError("Invalid social login intent.")
    claims: dict[str, Any] = {
        "sub": f"social:{provider}",
        "social_provider": provider,
        "social_nonce": nonce,
        "social_intent": normalized_intent,
        "typ": "social_state",
    }
    cleaned_invite = (invite_id or "").strip()
    if cleaned_invite:
        claims["social_invite_id"] = cleaned_invite
    cleaned_terms = (terms_version or "").strip()
    if cleaned_terms:
        claims["social_terms_version"] = cleaned_terms
    return _encode_aux_token(claims, expire_minutes=10)


def parse_social_state_details(state: str) -> SocialStateClaims:
    claims = _decode_aux_token(state)
    if str(claims.get("typ") or "") != "social_state":
        raise ValueError("Invalid social login state.")
    provider = str(claims.get("social_provider") or "").strip().lower()
    nonce = str(claims.get("social_nonce") or "").strip()
    if not provider or not nonce:
        raise ValueError("Invalid social login state.")
    raw_intent = str(claims.get("social_intent") or SOCIAL_INTENT_LOGIN).strip().lower()
    if raw_intent not in VALID_SOCIAL_INTENTS:
        raise ValueError("Invalid social login state.")
    invite_id = str(claims.get("social_invite_id") or "").strip() or None
    terms_version = str(claims.get("social_terms_version") or "").strip() or None
    return SocialStateClaims(
        provider=provider,
        nonce=nonce,
        invite_id=invite_id,
        intent=raw_intent,
        terms_version=terms_version,
    )


def parse_social_state_claims(state: str) -> tuple[str, str, str | None]:
    details = parse_social_state_details(state)
    return details.provider, details.nonce, details.invite_id


def parse_social_state_token(state: str) -> tuple[str, str]:
    details = parse_social_state_details(state)
    return details.provider, details.nonce


def create_social_exchange_token(*, user_id: str) -> str:
    return _encode_aux_token(
        {
            "sub": user_id,
            "typ": "social_exchange",
            "jti": secrets.token_urlsafe(16),
        },
        expire_minutes=2,
    )


def parse_social_exchange_token_claims(token: str) -> tuple[str, str, datetime]:
    claims = _decode_aux_token(token)
    if str(claims.get("typ") or "") != "social_exchange":
        raise ValueError("Invalid social sign-in token.")
    user_id = str(claims.get("sub") or "").strip()
    jti = str(claims.get("jti") or "").strip()
    exp_raw = claims.get("exp")
    if not user_id or not jti or exp_raw is None:
        raise ValueError("Invalid social sign-in token.")
    return user_id, jti, datetime.fromtimestamp(int(exp_raw), tz=UTC)


def parse_social_exchange_token(token: str) -> str:
    user_id, _jti, _exp = parse_social_exchange_token_claims(token)
    return user_id


def _apple_client_secret(config: SocialProviderConfig) -> str:
    team_id = os.getenv("APPLE_OAUTH_TEAM_ID", "").strip()
    key_id = os.getenv("APPLE_OAUTH_KEY_ID", "").strip()
    private_key = os.getenv("APPLE_OAUTH_PRIVATE_KEY", "").strip().replace("\\n", "\n")
    if not team_id or not key_id or not private_key:
        raise ValueError("Apple sign-in is not configured.")
    now = int(time.time())
    token = jwt.encode(
        {
            "iss": team_id,
            "iat": now,
            "exp": now + 86400 * 150,
            "aud": _APPLE_AUDIENCE,
            "sub": config.client_id,
        },
        private_key,
        algorithm="ES256",
        headers={"kid": key_id},
    )
    return token if isinstance(token, str) else token.decode("utf-8")


def build_social_authorization_url(
    config: SocialProviderConfig,
    *,
    state: str,
    nonce: str,
    code_challenge: str,
) -> str:
    redirect_uri = social_redirect_uri()
    if config.provider == "github":
        require_allowed_egress_url(_GITHUB_AUTHORIZE)
        params = {
            "client_id": config.client_id,
            "redirect_uri": redirect_uri,
            "scope": config.scopes,
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        return f"{_GITHUB_AUTHORIZE}?{urlencode(params)}"
    discovery = fetch_oidc_discovery(config.discovery_url)
    params = {
        "response_type": "code",
        "client_id": config.client_id,
        "redirect_uri": redirect_uri,
        "scope": config.scopes,
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    if config.provider == "apple":
        params["response_mode"] = "form_post"
    return f"{discovery.authorization_endpoint}?{urlencode(params)}"


def _token_request(config: SocialProviderConfig, *, code: str, code_verifier: str) -> dict[str, Any]:
    redirect_uri = social_redirect_uri()
    if config.provider == "github":
        token_endpoint = _GITHUB_TOKEN
        client_secret = config.client_secret
    else:
        discovery = fetch_oidc_discovery(config.discovery_url)
        token_endpoint = discovery.token_endpoint
        client_secret = _apple_client_secret(config) if config.provider == "apple" else config.client_secret
    require_allowed_egress_url(token_endpoint)
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": config.client_id,
        "client_secret": client_secret,
        "code_verifier": code_verifier,
    }
    with httpx.Client(timeout=20.0) as client:
        response = client.post(token_endpoint, data=data, headers={"Accept": "application/json"})
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Invalid token response from the sign-in provider.")
    return payload


def _claim_email_verified(claims: dict[str, Any], *, provider: str) -> bool:
    raw = claims.get("email_verified")
    if raw is True or str(raw).strip().lower() == "true":
        return True
    if provider == "microsoft" and raw is None:
        # Do not trust a missing email_verified on multi-tenant Microsoft tokens unless
        # xms_edov confirms domain-owner verification or the app tenant is explicitly pinned.
        xms_edov = claims.get("xms_edov")
        if xms_edov in {True, 1} or str(xms_edov or "").strip().lower() in {"1", "true"}:
            return True
        pinned_tenant = (
            os.getenv("MICROSOFT_OAUTH_TENANT", "").strip().lower()
            or os.getenv("SOCIAL_MICROSOFT_TENANT", "").strip().lower()
        )
        token_tid = str(claims.get("tid") or "").strip().lower()
        if (
            pinned_tenant
            and pinned_tenant not in {"common", "organizations", "consumers"}
            and token_tid == pinned_tenant
        ):
            return True
        return False
    return False


def _microsoft_graph_profile(access_token: str) -> dict[str, Any]:
    """Fetch Microsoft Graph /v1.0/me profile when OIDC id_token omits email or name."""
    if not access_token:
        return {}
    try:
        require_allowed_egress_url(_MICROSOFT_GRAPH_ME)
        with httpx.Client(timeout=15.0) as client:
            response = client.get(
                _MICROSOFT_GRAPH_ME,
                headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
            )
            response.raise_for_status()
            payload = response.json()
        return payload if isinstance(payload, dict) else {}
    except (httpx.HTTPError, ValueError):
        return {}


def _github_identity(access_token: str) -> dict[str, str]:
    require_allowed_egress_url(_GITHUB_USER)
    require_allowed_egress_url(_GITHUB_EMAILS)
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/vnd.github+json",
    }
    with httpx.Client(timeout=15.0) as client:
        user_response = client.get(_GITHUB_USER, headers=headers)
        user_response.raise_for_status()
        profile = user_response.json()
        email_response = client.get(_GITHUB_EMAILS, headers=headers)
        email_response.raise_for_status()
        emails = email_response.json()
    if not isinstance(profile, dict) or not isinstance(emails, list):
        raise ValueError("GitHub did not return a usable profile.")
    subject = str(profile.get("id") or "").strip()
    verified = ""
    for item in emails:
        if not isinstance(item, dict):
            continue
        if item.get("verified") is True and item.get("primary") is True:
            verified = str(item.get("email") or "").strip().lower()
            break
    if not verified:
        for item in emails:
            if isinstance(item, dict) and item.get("verified") is True:
                verified = str(item.get("email") or "").strip().lower()
                break
    if not subject:
        raise ValueError("GitHub did not return an account id.")
    display = str(profile.get("name") or profile.get("login") or "").strip()
    if "@" not in verified:
        fallback_email = str(profile.get("email") or "").strip().lower()
        return {
            "subject": subject,
            "email": fallback_email if "@" in fallback_email else "",
            "display_name": display,
            "email_verified": "false",
        }
    return {"subject": subject, "email": verified, "display_name": display, "email_verified": "true"}


def resolve_social_identity(
    provider: str,
    *,
    code: str,
    code_verifier: str,
    nonce: str,
) -> dict[str, str]:
    config = social_provider_config(provider)
    if config is None:
        raise ValueError("Social sign-in is not configured.")
    token_payload = _token_request(config, code=code, code_verifier=code_verifier)
    if config.provider == "github":
        access_token = str(token_payload.get("access_token") or "").strip()
        if not access_token:
            raise ValueError("GitHub did not return an access token.")
        return _github_identity(access_token)
    discovery = fetch_oidc_discovery(config.discovery_url)
    claims = verify_oidc_id_token(
        str(token_payload.get("id_token") or ""),
        discovery=discovery,
        client_id=config.client_id,
        nonce=nonce,
    )
    if config.provider == "microsoft":
        subject = str(claims.get("oid") or claims.get("sub") or "").strip()
    else:
        subject = str(claims.get("sub") or "").strip()
    if not subject:
        raise ValueError("The sign-in provider did not return an account id.")

    email = str(claims.get("email") or "").strip().lower()
    display = str(claims.get("name") or "").strip()
    is_verified = "@" in email and _claim_email_verified(claims, provider=config.provider)

    if config.provider == "microsoft" and ("@" not in email or not display):
        access_token = str(token_payload.get("access_token") or "").strip()
        graph = _microsoft_graph_profile(access_token)
        if not display:
            display = str(graph.get("displayName") or "").strip()
        if "@" not in email:
            for candidate in (
                graph.get("mail"),
                claims.get("preferred_username"),
                graph.get("userPrincipalName"),
            ):
                cleaned = str(candidate or "").strip().lower()
                if "@" in cleaned:
                    email = cleaned
                    break
            # Re-evaluate verification ONLY from explicit id_token claims (email_verified / xms_edov / pinned tenant)
            is_verified = "@" in email and "#ext#" not in email and _claim_email_verified(claims, provider="microsoft")

    return {
        "subject": subject,
        "email": email if "@" in email else "",
        "display_name": display,
        "email_verified": "true" if is_verified else "false",
    }
