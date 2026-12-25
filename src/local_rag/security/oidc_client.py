"""OIDC discovery, authorization, and token exchange."""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from local_rag.db.org_sso_config_store import OrgSsoConfigRow, decrypt_org_sso_client_secret
from local_rag.security.egress_policy import require_allowed_egress_url
from local_rag.security.jwt_auth import _algorithm, _secret_key

_ALLOWED_ID_TOKEN_ALGS = (
    "RS256",
    "RS384",
    "RS512",
    "ES256",
    "ES384",
    "ES512",
    "PS256",
    "PS384",
    "PS512",
)
_ID_TOKEN_LEEWAY_SECONDS = 60
_CLIENT_ID_REQUIRED = "client_id is required for OIDC."


@dataclass(frozen=True)
class OidcDiscovery:
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    userinfo_endpoint: str | None
    jwks_uri: str | None


def oidc_redirect_uri() -> str:
    base = os.getenv("SMARTD_PUBLIC_API_URL", "").strip().rstrip("/")
    if not base:
        raise RuntimeError("SMARTD_PUBLIC_API_URL is required for OIDC SSO.")
    return f"{base}/api/auth/sso/callback"


def _encode_aux_token(claims: dict[str, Any], *, expire_minutes: int) -> str:
    secret = _secret_key()
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET_KEY must be at least 32 characters.")
    from datetime import UTC, datetime, timedelta

    payload = dict(claims)
    payload.setdefault("jti", str(uuid.uuid4()))
    expires = datetime.now(UTC) + timedelta(minutes=max(1, expire_minutes))
    payload["exp"] = int(expires.timestamp())
    token = jwt.encode(payload, secret, algorithm=_algorithm())
    return token if isinstance(token, str) else token.decode("utf-8")


def _decode_aux_token(token: str) -> dict[str, Any]:
    secret = _secret_key()
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET_KEY must be at least 32 characters.")
    try:
        payload = jwt.decode(token, secret, algorithms=[_algorithm()])
    except jwt.ExpiredSignatureError as exc:
        raise ValueError("state_expired") from exc
    except jwt.PyJWTError as exc:
        raise ValueError("Invalid SSO token.") from exc
    return dict(payload) if isinstance(payload, dict) else {}


def fetch_oidc_discovery(discovery_url: str) -> OidcDiscovery:
    url = (discovery_url or "").strip().rstrip("/")
    if not url:
        raise ValueError("discovery_url is required for OIDC.")
    well_known = url if url.endswith("/.well-known/openid-configuration") else f"{url}/.well-known/openid-configuration"
    require_allowed_egress_url(well_known)
    with httpx.Client(timeout=15.0) as client:
        response = client.get(well_known)
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Invalid OIDC discovery document.")
    issuer = str(payload.get("issuer") or "").strip()
    auth_endpoint = str(payload.get("authorization_endpoint") or "").strip()
    token_endpoint = str(payload.get("token_endpoint") or "").strip()
    if not issuer or not auth_endpoint or not token_endpoint:
        raise ValueError("OIDC discovery document is missing required endpoints.")
    userinfo = str(payload.get("userinfo_endpoint") or "").strip() or None
    jwks = str(payload.get("jwks_uri") or "").strip() or None
    if not jwks:
        raise ValueError("OIDC discovery document is missing jwks_uri.")
    require_allowed_egress_url(token_endpoint)
    require_allowed_egress_url(jwks)
    if userinfo:
        require_allowed_egress_url(userinfo)
    return OidcDiscovery(
        issuer=issuer,
        authorization_endpoint=auth_endpoint,
        token_endpoint=token_endpoint,
        userinfo_endpoint=userinfo,
        jwks_uri=jwks,
    )


def create_sso_state_token(*, org_id: str, nonce: str) -> str:
    return _encode_aux_token(
        {"sub": f"sso:{org_id}", "sso_org_id": org_id, "sso_nonce": nonce, "typ": "sso_state"},
        expire_minutes=10,
    )


def parse_sso_state_token(state: str) -> tuple[str, str]:
    claims = _decode_aux_token(state)
    if str(claims.get("typ") or "") != "sso_state":
        raise ValueError("Invalid SSO state token.")
    org_id = str(claims.get("sso_org_id") or "").strip()
    nonce = str(claims.get("sso_nonce") or "").strip()
    if not org_id or not nonce:
        raise ValueError("Invalid SSO state token.")
    return org_id, nonce


def new_pkce_verifier() -> str:
    return secrets.token_urlsafe(64)


def pkce_s256_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def build_authorization_url(
    row: OrgSsoConfigRow,
    *,
    state: str,
    nonce: str,
    code_challenge: str,
) -> str:
    discovery = fetch_oidc_discovery(str(row.discovery_url or ""))
    client_id = str(row.client_id or "").strip()
    nonce_value = (nonce or "").strip()
    challenge = (code_challenge or "").strip()
    if not client_id:
        raise ValueError(_CLIENT_ID_REQUIRED)
    if not nonce_value or not challenge:
        raise ValueError("OIDC nonce and PKCE challenge are required.")
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": oidc_redirect_uri(),
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce_value,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return f"{discovery.authorization_endpoint}?{urlencode(params)}"


def exchange_oidc_code(row: OrgSsoConfigRow, *, code: str, code_verifier: str) -> dict[str, Any]:
    discovery = fetch_oidc_discovery(str(row.discovery_url or ""))
    client_id = str(row.client_id or "").strip()
    client_secret = decrypt_org_sso_client_secret(row)
    verifier = (code_verifier or "").strip()
    if not client_id:
        raise ValueError(_CLIENT_ID_REQUIRED)
    if not verifier:
        raise ValueError("OIDC PKCE verifier is required.")
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": oidc_redirect_uri(),
        "client_id": client_id,
        "code_verifier": verifier,
    }
    if client_secret:
        data["client_secret"] = client_secret
    with httpx.Client(timeout=20.0) as client:
        response = client.post(
            discovery.token_endpoint,
            data=data,
            headers={"Accept": "application/json"},
        )
        response.raise_for_status()
        token_payload = response.json()
    if not isinstance(token_payload, dict):
        raise ValueError("Invalid token response from IdP.")
    return token_payload


_EMAIL_CLAIM_KEYS = ("email", "preferred_username", "upn")


def _email_from_claim_dict(claims: dict[str, Any]) -> str | None:
    for key in _EMAIL_CLAIM_KEYS:
        value = str(claims.get(key) or "").strip()
        if "@" in value:
            return value.lower()
    return None


def _email_from_userinfo(access_token: str, discovery: OidcDiscovery) -> str | None:
    if not access_token or not discovery.userinfo_endpoint:
        return None
    with httpx.Client(timeout=15.0) as client:
        response = client.get(
            discovery.userinfo_endpoint,
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
        )
        response.raise_for_status()
        profile = response.json()
    if not isinstance(profile, dict):
        return None
    return _email_from_claim_dict(profile)


def verify_oidc_id_token(
    id_token: str,
    *,
    discovery: OidcDiscovery,
    client_id: str,
    nonce: str,
) -> dict[str, Any]:
    token = (id_token or "").strip()
    expected_nonce = (nonce or "").strip()
    audience = (client_id or "").strip()
    if not token:
        raise ValueError("OIDC response did not include an ID token.")
    if not expected_nonce:
        raise ValueError("OIDC nonce is missing.")
    if not audience:
        raise ValueError(_CLIENT_ID_REQUIRED)
    if not discovery.jwks_uri:
        raise ValueError("OIDC discovery document is missing jwks_uri.")
    require_allowed_egress_url(discovery.jwks_uri)
    try:
        signing_key = jwt.PyJWKClient(discovery.jwks_uri).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=list(_ALLOWED_ID_TOKEN_ALGS),
            audience=audience,
            issuer=discovery.issuer,
            leeway=_ID_TOKEN_LEEWAY_SECONDS,
            options={"require": ["exp", "iss", "aud"]},
        )
    except jwt.InvalidAlgorithmError as exc:
        raise ValueError("OIDC ID token algorithm is not allowed.") from exc
    except (jwt.PyJWTError, jwt.PyJWKClientError) as exc:
        raise ValueError("OIDC ID token verification failed.") from exc
    if not isinstance(claims, dict):
        raise ValueError("OIDC ID token verification failed.")
    token_nonce = str(claims.get("nonce") or "").strip()
    if not token_nonce or token_nonce != expected_nonce:
        raise ValueError("OIDC nonce mismatch.")
    # OpenID Connect Core 3.1.3.7: when aud contains multiple audiences, azp must equal client_id.
    raw_aud = claims.get("aud")
    raw_azp = str(claims.get("azp") or "").strip()
    if isinstance(raw_aud, list) and len(raw_aud) > 1:
        if not raw_azp or raw_azp != audience:
            raise ValueError("OIDC authorized party (azp) mismatch.")
    elif raw_azp and raw_azp != audience:
        raise ValueError("OIDC authorized party (azp) mismatch.")
    return claims


@dataclass(frozen=True)
class OidcIdentity:
    issuer: str
    subject: str
    email: str | None
    email_verified: bool | None


def resolve_oidc_identity(
    token_payload: dict[str, Any],
    row: OrgSsoConfigRow,
    *,
    nonce: str,
) -> OidcIdentity:
    discovery = fetch_oidc_discovery(str(row.discovery_url or ""))
    claims = verify_oidc_id_token(
        str(token_payload.get("id_token") or ""),
        discovery=discovery,
        client_id=str(row.client_id or ""),
        nonce=nonce,
    )
    issuer = str(claims.get("iss") or discovery.issuer or "").strip()
    subject = str(claims.get("sub") or "").strip()
    if not issuer or not subject:
        raise ValueError("OIDC ID token is missing issuer or subject.")
    email = _email_from_claim_dict(claims)
    raw_verified = claims.get("email_verified")
    email_verified: bool | None = bool(raw_verified) if raw_verified is not None else None
    if not email:
        access_token = str(token_payload.get("access_token") or "").strip()
        email = _email_from_userinfo(access_token, discovery)
    return OidcIdentity(
        issuer=issuer,
        subject=subject,
        email=email,
        email_verified=email_verified,
    )


def resolve_oidc_email(
    token_payload: dict[str, Any],
    row: OrgSsoConfigRow,
    *,
    nonce: str,
) -> str:
    discovery = fetch_oidc_discovery(str(row.discovery_url or ""))
    claims = verify_oidc_id_token(
        str(token_payload.get("id_token") or ""),
        discovery=discovery,
        client_id=str(row.client_id or ""),
        nonce=nonce,
    )
    email = _email_from_claim_dict(claims)
    if email:
        return email
    access_token = str(token_payload.get("access_token") or "").strip()
    email = _email_from_userinfo(access_token, discovery)
    if email:
        return email
    raise ValueError("OIDC response did not include an email address.")


def create_sso_exchange_token(*, user_id: str, org_id: str) -> str:
    return _encode_aux_token(
        {
            "sub": user_id,
            "sso_org_id": org_id,
            "typ": "sso_exchange",
            "jti": secrets.token_urlsafe(16),
        },
        expire_minutes=2,
    )


def parse_sso_exchange_token_claims(token: str) -> tuple[str, str, str, datetime]:
    claims = _decode_aux_token(token)
    if str(claims.get("typ") or "") != "sso_exchange":
        raise ValueError("Invalid SSO exchange token.")
    user_id = str(claims.get("sub") or "").strip()
    org_id = str(claims.get("sso_org_id") or "").strip()
    jti = str(claims.get("jti") or "").strip()
    exp_raw = claims.get("exp")
    if not user_id or not org_id or not jti or exp_raw is None:
        raise ValueError("Invalid SSO exchange token.")
    expires_at = datetime.fromtimestamp(int(exp_raw), tz=UTC)
    return user_id, org_id, jti, expires_at


def parse_sso_exchange_token(token: str) -> tuple[str, str]:
    user_id, org_id, _jti, _exp = parse_sso_exchange_token_claims(token)
    return user_id, org_id


def new_sso_nonce() -> str:
    return secrets.token_urlsafe(16)


def test_oidc_config(row: OrgSsoConfigRow) -> dict[str, object]:
    discovery = fetch_oidc_discovery(str(row.discovery_url or ""))
    client_id = str(row.client_id or "").strip()
    if not client_id:
        raise ValueError("client_id is required.")
    if not decrypt_org_sso_client_secret(row):
        raise ValueError("client_secret is required for confidential OIDC clients.")
    return {
        "ok": True,
        "issuer": discovery.issuer,
        "authorization_endpoint": discovery.authorization_endpoint,
        "token_endpoint": discovery.token_endpoint,
        "client_id": client_id,
        "redirect_uri": oidc_redirect_uri(),
        "tested_at": int(time.time()),
    }
