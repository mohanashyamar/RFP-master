"""Real-stack integration tests for auth, JWT, Argon2, CSRF, cookies, MFA, and redirects.

All assertions exercise real production modules with zero internal mocks.
"""

from __future__ import annotations

import time

import jwt

import pytest
from fastapi import HTTPException, Response
from starlette.requests import Request

from api.services.auth_cookies import (
    REFRESH_COOKIE_NAME,
    clear_refresh_token_cookie,
    get_refresh_token_from_cookie,
    is_secure_cookie_request,
    set_refresh_token_cookie,
    verify_cookie_csrf,
)
from local_rag.security.jwt_auth import (
    create_access_token,
    decode_access_token,
    decode_access_token_allow_expired,
    is_jwt_configured,
    resolve_bearer_token,
)
from local_rag.security.mfa_totp import (
    generate_recovery_codes,
    generate_totp_secret,
    normalize_recovery_code,
    provisioning_uri,
    totp_code,
    verify_totp_code_with_step,
)
from local_rag.security.password import (
    hash_password,
    verify_password,
    verify_password_or_dummy,
)
from local_rag.security.password_blocklist import is_common_password
from local_rag.security.safe_redirect import sanitize_return_to


def _make_request(
    *,
    scheme: str = "http",
    host: str = "localhost:8000",
    headers: dict[str, str] | None = None,
    cookies: dict[str, str] | None = None,
) -> Request:
    raw_headers: list[tuple[bytes, bytes]] = [(b"host", host.encode("latin-1"))]
    if headers:
        for k, v in headers.items():
            raw_headers.append((k.lower().encode("latin-1"), v.encode("latin-1")))
    if cookies:
        cookie_str = "; ".join(f"{k}={v}" for k, v in cookies.items())
        raw_headers.append((b"cookie", cookie_str.encode("latin-1")))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": scheme,
        "path": "/api/auth/refresh",
        "raw_path": b"/api/auth/refresh",
        "query_string": b"",
        "headers": raw_headers,
        "client": ("127.0.0.1", 50000),
        "server": (host.split(":")[0], 8000),
    }
    return Request(scope)


def test_real_argon2_hashing_and_nist_password_blocklist() -> None:
    """Argon2id hashing, timing-safe dummy verify, and breached-password blocklist."""
    pw = "correct-horse-battery-staple-2026!"
    hashed = hash_password(pw)
    assert hashed.startswith("$argon2")
    assert verify_password(pw, hashed) is True
    assert verify_password("wrong-password", hashed) is False
    assert verify_password_or_dummy(pw, hashed) is True
    assert verify_password_or_dummy(pw, None) is False

    assert is_common_password("password12345") is True
    assert is_common_password("qwerty123456") is True
    assert is_common_password(pw) is False


def test_real_jwt_mint_decode_expiry_and_tamper_rejection(jwt_secret_env: str) -> None:
    """Real JWT tokens must round-trip claims and reject tampering or expiry."""
    assert is_jwt_configured() is True
    token, jti = create_access_token(
        "user-integ-42",
        token_version=3,
        is_platform_admin=False,
        expire_minutes=10,
    )
    assert len(jti) >= 8
    assert resolve_bearer_token(f"Bearer {token}") == token
    assert resolve_bearer_token("Basic abc") == ""

    claims = decode_access_token(token)
    assert claims is not None
    assert claims.user_id == "user-integ-42"
    assert claims.token_version == 3
    assert claims.is_platform_admin is False
    assert claims.jti == jti

    # Tampered signature must be rejected
    tampered = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
    assert decode_access_token(tampered) is None

    # Expired token rejected by decode_access_token, accepted by allow_expired
    expired_tok = jwt.encode(
        {
            "sub": "user-integ-42",
            "jti": "expired-jti-001",
            "ver": 3,
            "adm": False,
            "exp": int(time.time()) - 120,
        },
        jwt_secret_env,
        algorithm="HS256",
    )
    assert decode_access_token(expired_tok) is None
    expired_claims = decode_access_token_allow_expired(expired_tok)
    assert expired_claims is not None
    assert expired_claims.user_id == "user-integ-42"


def test_real_refresh_cookie_attributes_and_csrf_guard() -> None:
    """Refresh cookies must enforce HttpOnly/SameSite/Secure and CSRF origin checks."""
    local_req = _make_request(scheme="http", host="localhost:8000")
    prod_req = _make_request(
        scheme="http",
        host="rag.example.com",
        headers={"x-forwarded-proto": "https"},
    )
    assert is_secure_cookie_request(local_req) is False
    assert is_secure_cookie_request(prod_req) is True

    resp = Response()
    set_refresh_token_cookie(resp, "tok-secret-value", request=prod_req, max_age=3600)
    set_cookie = resp.headers.get("set-cookie", "")
    assert f"{REFRESH_COOKIE_NAME}=tok-secret-value" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Secure" in set_cookie
    assert "SameSite=lax" in set_cookie or "samesite=lax" in set_cookie.lower()

    req_with_cookie = _make_request(
        scheme="https",
        host="rag.example.com",
        headers={"origin": "https://rag.example.com"},
        cookies={REFRESH_COOKIE_NAME: "tok-secret-value"},
    )
    assert get_refresh_token_from_cookie(req_with_cookie) == "tok-secret-value"
    verify_cookie_csrf(req_with_cookie)

    cross_origin_req = _make_request(
        scheme="https",
        host="rag.example.com",
        headers={"origin": "https://evil.attacker.test"},
        cookies={REFRESH_COOKIE_NAME: "tok-secret-value"},
    )
    with pytest.raises(HTTPException) as exc_info:
        verify_cookie_csrf(cross_origin_req)
    assert exc_info.value.status_code == 403

    clear_resp = Response()
    clear_refresh_token_cookie(clear_resp, request=prod_req)
    assert f"{REFRESH_COOKIE_NAME}=" in clear_resp.headers.get("set-cookie", "")


def test_real_totp_mfa_replay_protection_and_safe_redirect() -> None:
    """Real TOTP codes must verify once per time step and reject replays; redirects stay local."""
    secret = generate_totp_secret()
    now = int(time.time())
    code = totp_code(secret, when=now)
    assert len(code) == 6 and code.isdigit()

    step = verify_totp_code_with_step(secret, code, now_unix=now)
    assert step is not None
    # Replaying the exact same step must fail
    assert verify_totp_code_with_step(secret, code, last_accepted_step=step, now_unix=now) is None

    uri = provisioning_uri(secret_b32=secret, account="alice@example.com")
    assert uri.startswith("otpauth://totp/")
    assert "alice%40example.com" in uri or "alice@example.com" in uri

    codes = generate_recovery_codes(count=6)
    assert len(codes) == 6
    assert len(set(codes)) == 6
    assert normalize_recovery_code(codes[0].lower()) == normalize_recovery_code(codes[0])

    assert sanitize_return_to("/app/workspace?tab=docs") == "/app/workspace?tab=docs"
    assert sanitize_return_to("https://evil.example/phish") is None
    assert sanitize_return_to("//evil.example/phish") is None
