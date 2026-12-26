"""HttpOnly refresh token cookie helpers and CSRF guards for browser auth."""

from __future__ import annotations

import os
from urllib.parse import urlparse

from fastapi import HTTPException, Request, Response
from typing import NoReturn

from api.deps.client_ip import _is_trusted, _trusted_proxies

REFRESH_COOKIE_NAME = "rag_studio_refresh_token"
REFRESH_COOKIE_PATH = "/api/auth"
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "testserver"})


def _is_trusted_proxy_request(request: Request | None) -> bool:
    """Return True only when the direct TCP peer is listed in TRUSTED_PROXY_IPS/HOSTS."""
    client = getattr(request, "client", None) if request is not None else None
    if client is None:
        return False
    peer = (getattr(client, "host", None) or "").strip()
    if not peer:
        return False
    exact_ips, networks = _trusted_proxies()
    return _is_trusted(peer, exact_ips, networks)


def is_secure_cookie_request(request: Request | None) -> bool:
    """Return True when refresh cookies should carry the Secure attribute."""
    if os.getenv("AUTH_COOKIE_INSECURE", "").strip().lower() in {"1", "true", "yes"}:
        return False
    if request is None:
        return True
    trusted_proxy = _is_trusted_proxy_request(request)
    if trusted_proxy:
        forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
        if forwarded_proto == "https":
            return True
    if getattr(request.url, "scheme", "") == "https":
        return True
    forwarded_host = (
        (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
        if trusted_proxy
        else ""
    )
    host_header = (
        forwarded_host
        or (request.headers.get("host") or "").strip()
        or (getattr(request.url, "hostname", None) or "")
    )
    hostname = host_header.split(":")[0].strip("[]").lower()
    return hostname not in _LOCAL_HOSTS


def set_refresh_token_cookie(
    response: Response,
    refresh_token: str,
    *,
    request: Request | None = None,
    max_age: int | None = None,
) -> None:
    """Attach the rotating refresh token as an HttpOnly, SameSite=Lax cookie."""
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=is_secure_cookie_request(request),
        samesite="lax",
        path=REFRESH_COOKIE_PATH,
        max_age=max_age,
    )


def clear_refresh_token_cookie(
    response: Response,
    *,
    request: Request | None = None,
) -> None:
    """Expire the refresh token cookie immediately on logout or invalidation."""
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value="",
        httponly=True,
        secure=is_secure_cookie_request(request),
        samesite="lax",
        path=REFRESH_COOKIE_PATH,
        max_age=0,
        expires=0,
    )


def clear_refresh_cookie_headers(request: Request | None = None) -> dict[str, str]:
    """Build Set-Cookie header dict that expires any stale refresh cookie on 401 errors."""
    tmp = Response()
    clear_refresh_token_cookie(tmp, request=request)
    cookie_header = tmp.headers.get("set-cookie")
    return {"Set-Cookie": cookie_header} if cookie_header else {}


def raise_refresh_unauthorized(
    request: Request | None = None,
    detail: str = "Invalid or expired refresh token.",
) -> NoReturn:
    """Raise HTTP 401 while also clearing any stale refresh cookie on the response."""
    raise HTTPException(
        status_code=401,
        detail=detail,
        headers=clear_refresh_cookie_headers(request),
    )


def get_refresh_token_from_cookie(request: Request | None) -> str | None:
    """Read the refresh token from the HttpOnly cookie if present."""
    if request is None:
        return None
    raw = (request.cookies.get(REFRESH_COOKIE_NAME) or "").strip()
    return raw or None


def _normalized_host(header_value: str) -> str:
    return header_value.split(",")[0].strip().lower()


def verify_cookie_csrf(request: Request | None) -> None:
    """Reject cross-site cookie-authenticated POST requests (defense-in-depth with SameSite=Lax)."""
    if request is None:
        return
    sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if sec_fetch_site == "cross-site":
        raise HTTPException(status_code=403, detail="Cross-site auth request blocked.")

    origin = (request.headers.get("origin") or "").strip()
    referer = (request.headers.get("referer") or "").strip()
    source = origin or referer
    if not source:
        return

    parsed = urlparse(source)
    source_netloc = (parsed.netloc or "").strip().lower()
    trusted_host = (
        request.headers.get("x-forwarded-host")
        if _is_trusted_proxy_request(request)
        else None
    )
    expected_host = _normalized_host(
        trusted_host or request.headers.get("host") or ""
    )
    if expected_host and source_netloc and source_netloc != expected_host:
        raise HTTPException(status_code=403, detail="Cross-site auth request blocked.")


def resolve_refresh_token(
    request: Request,
    body_token: str | None,
    *,
    required: bool = False,
) -> str:
    """Resolve refresh token from JSON body (API clients) or HttpOnly cookie (browsers + CSRF check)."""
    cleaned = (body_token or "").strip()
    if cleaned:
        return cleaned
    verify_cookie_csrf(request)
    cookie_token = get_refresh_token_from_cookie(request) or ""
    if required and len(cookie_token) < 16:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token.")
    return cookie_token
