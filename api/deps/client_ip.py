"""Resolve the client IP used for trial-start rate limits."""

from __future__ import annotations

import os

from starlette.requests import Request


def _trusted_proxy_ips() -> set[str]:
    raw = os.getenv("TRUSTED_PROXY_IPS", "")
    return {item.strip() for item in raw.split(",") if item.strip()}


def resolve_client_ip(request: Request) -> str:
    """Return the caller IP.

    ``X-Forwarded-For`` is used only when the direct peer is listed in
    ``TRUSTED_PROXY_IPS``. Otherwise the socket address is used, so a visitor
    cannot pick their own rate-limit bucket by sending a forwarded header.
    """
    peer = ""
    if request.client is not None:
        peer = (request.client.host or "").strip()
    if peer and peer in _trusted_proxy_ips():
        forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        if forwarded:
            return forwarded
    return peer or "unknown"
