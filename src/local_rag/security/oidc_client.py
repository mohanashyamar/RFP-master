"""OIDC discovery, authorization, and token exchange."""

from __future__ import annotations

import base64
import json
import os
import secrets
import time
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from local_rag.db.org_sso_config_store import OrgSsoConfigRow, decrypt_org_sso_client_secret
from local_rag.security.jwt_auth import _algorithm, _secret_key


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
    except jwt.PyJWTError as exc:
        raise ValueError("Invalid SSO token.") from exc
    return dict(payload) if isinstance(payload, dict) else {}


def fetch_oidc_discovery(discovery_url: str) -> OidcDiscovery:
    url = (discovery_url or "").strip().rstrip("/")
    if not url:
        raise ValueError("discovery_url is required for OIDC.")
    well_known = url if url.endswith("/.well-known/openid-configuration") else f"{url}/.well-known/openid-configuration"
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


def build_authorization_url(row: OrgSsoConfigRow, *, state: str) -> str:
    discovery = fetch_oidc_discovery(str(row.discovery_url or ""))
    client_id = str(row.client_id or "").strip()
    if not client_id:
        raise ValueError("client_id is required for OIDC.")
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": oidc_redirect_uri(),
        "scope": "openid email profile",
        "state": state,
    }
    return f"{discovery.authorization_endpoint}?{urlencode(params)}"


def exchange_oidc_code(row: OrgSsoConfigRow, *, code: str) -> dict[str, Any]:
    discovery = fetch_oidc_discovery(str(row.discovery_url or ""))
    client_id = str(row.client_id or "").strip()
    client_secret = decrypt_org_sso_client_secret(row)
    if not client_id:
        raise ValueError("client_id is required for OIDC.")
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": oidc_redirect_uri(),
        "client_id": client_id,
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


def resolve_oidc_email(token_payload: dict[str, Any], row: OrgSsoConfigRow) -> str:
    id_token = str(token_payload.get("id_token") or "").strip()
    if id_token:
        email = _email_from_claim_dict(_decode_unverified_jwt_payload(id_token))
        if email:
            return email
    access_token = str(token_payload.get("access_token") or "").strip()
    discovery = fetch_oidc_discovery(str(row.discovery_url or ""))
    email = _email_from_userinfo(access_token, discovery)
    if email:
        return email
    raise ValueError("OIDC response did not include an email address.")


def create_sso_exchange_token(*, user_id: str, org_id: str) -> str:
    return _encode_aux_token(
        {"sub": user_id, "sso_org_id": org_id, "typ": "sso_exchange"},
        expire_minutes=2,
    )


def parse_sso_exchange_token(token: str) -> tuple[str, str]:
    claims = _decode_aux_token(token)
    if str(claims.get("typ") or "") != "sso_exchange":
        raise ValueError("Invalid SSO exchange token.")
    user_id = str(claims.get("sub") or "").strip()
    org_id = str(claims.get("sso_org_id") or "").strip()
    if not user_id or not org_id:
        raise ValueError("Invalid SSO exchange token.")
    return user_id, org_id


def new_sso_nonce() -> str:
    return secrets.token_urlsafe(16)


def _decode_unverified_jwt_payload(token: str) -> dict[str, Any]:
    parts = token.split(".")
    if len(parts) < 2:
        return {}
    payload = parts[1]
    padding = "=" * (-len(payload) % 4)
    try:
        raw = base64.urlsafe_b64decode(payload + padding)
        parsed = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError:
        return {}
    return dict(parsed) if isinstance(parsed, dict) else {}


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
