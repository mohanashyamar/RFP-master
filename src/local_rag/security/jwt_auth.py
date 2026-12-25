"""JWT access-token helpers (short-lived; org scope resolved separately)."""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt

from local_rag.logger import log


@dataclass(frozen=True)
class AccessTokenClaims:
    user_id: str
    jti: str
    token_version: int
    is_platform_admin: bool
    exp: int


def _secret_key() -> str:
    return os.getenv("JWT_SECRET_KEY", "").strip()


ALLOWED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})


def _algorithm() -> str:
    raw = (os.getenv("JWT_ALGORITHM", "HS256") or "HS256").strip()
    if raw not in ALLOWED_JWT_ALGORITHMS:
        raise ValueError(
            f"Unsupported JWT_ALGORITHM '{raw}'. Allowed algorithms: {', '.join(sorted(ALLOWED_JWT_ALGORITHMS))}."
        )
    return raw


def access_expire_minutes() -> int:
    raw = os.getenv("JWT_ACCESS_EXPIRE_MINUTES", "15").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 15


def is_jwt_configured() -> bool:
    return len(_secret_key()) >= 32


def resolve_bearer_token(authorization: str | None) -> str:
    raw = str(authorization or "").strip()
    if raw.lower().startswith("bearer "):
        return raw[7:].strip()
    return ""


def create_access_token(
    user_id: str,
    *,
    token_version: int,
    is_platform_admin: bool,
    expire_minutes: int | None = None,
) -> tuple[str, str]:
    """Return ``(encoded_token, jti)``."""
    secret = _secret_key()
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET_KEY must be at least 32 characters.")
    jti = str(uuid.uuid4())
    now = datetime.now(UTC)
    minutes = max(1, int(expire_minutes)) if expire_minutes is not None else access_expire_minutes()
    exp = now + timedelta(minutes=minutes)
    payload: dict[str, Any] = {
        "sub": user_id,
        "jti": jti,
        "ver": token_version,
        "adm": is_platform_admin,
        "exp": exp,
    }
    token = jwt.encode(payload, secret, algorithm=_algorithm())
    encoded = token if isinstance(token, str) else token.decode("utf-8")
    log.debug("[auth] Token issued user_id=%s jti=%.12s", user_id, jti)
    return encoded, jti


def _decode_token_payload(
    token: str,
    *,
    verify_exp: bool = True,
) -> dict | None:
    secret = _secret_key()
    if not secret:
        return None
    options: dict[str, Any] = {"require": ["sub", "jti", "ver", "adm", "exp"]}
    if not verify_exp:
        options["verify_exp"] = False
    try:
        return jwt.decode(token, secret, algorithms=[_algorithm()], options=options)
    except jwt.ExpiredSignatureError:
        log.debug("[auth] JWT expired token=%s...", token[:12])
        return None
    except jwt.PyJWTError as exc:
        log.warning("[security] JWT decode rejected token=%s... reason=%s", token[:12], exc)
        return None


def _claims_from_payload(payload: dict) -> AccessTokenClaims | None:
    user_id = str(payload.get("sub", "")).strip()
    jti = str(payload.get("jti", "")).strip()
    if not user_id or not jti:
        return None
    try:
        token_version = int(payload.get("ver", 0))
    except (TypeError, ValueError):
        return None
    exp_raw = payload.get("exp")
    try:
        exp = int(exp_raw)
    except (TypeError, ValueError):
        return None
    return AccessTokenClaims(
        user_id=user_id,
        jti=jti,
        token_version=token_version,
        is_platform_admin=bool(payload.get("adm")),
        exp=exp,
    )


def decode_access_token(token: str) -> AccessTokenClaims | None:
    payload = _decode_token_payload(token, verify_exp=True)
    if payload is None:
        return None
    return _claims_from_payload(payload)


def decode_access_token_allow_expired(token: str) -> AccessTokenClaims | None:
    """Decode token without expiry validation — use only for logout JTI revocation."""
    payload = _decode_token_payload(token, verify_exp=False)
    if payload is None:
        return None
    return _claims_from_payload(payload)
