"""JWT access-token helpers (short-lived; org scope resolved separately)."""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt


@dataclass(frozen=True)
class AccessTokenClaims:
    user_id: str
    jti: str
    token_version: int
    is_platform_admin: bool
    exp: int


def _secret_key() -> str:
    return os.getenv("JWT_SECRET_KEY", "").strip()


def _algorithm() -> str:
    return os.getenv("JWT_ALGORITHM", "HS256").strip() or "HS256"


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
) -> tuple[str, str]:
    """Return ``(encoded_token, jti)``."""
    secret = _secret_key()
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET_KEY must be at least 32 characters.")
    jti = str(uuid.uuid4())
    now = datetime.now(UTC)
    exp = now + timedelta(minutes=access_expire_minutes())
    payload: dict[str, Any] = {
        "sub": user_id,
        "jti": jti,
        "ver": token_version,
        "adm": is_platform_admin,
        "exp": exp,
    }
    token = jwt.encode(payload, secret, algorithm=_algorithm())
    encoded = token if isinstance(token, str) else token.decode("utf-8")
    return encoded, jti


def decode_access_token(token: str) -> AccessTokenClaims | None:
    secret = _secret_key()
    if not secret:
        return None
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[_algorithm()],
            options={"require": ["sub", "jti", "ver", "adm", "exp"]},
        )
    except jwt.PyJWTError:
        return None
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
