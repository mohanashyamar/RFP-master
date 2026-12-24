"""Resolve the client IP used for trial-start rate limits."""

from __future__ import annotations

import os
import socket

from starlette.requests import Request


def _trusted_proxy_ips() -> set[str]:
    ips = {item.strip() for item in os.getenv("TRUSTED_PROXY_IPS", "").split(",") if item.strip()}
    for host in os.getenv("TRUSTED_PROXY_HOSTS", "").split(","):
        name = host.strip()
        if not name:
            continue
        try:
            for info in socket.getaddrinfo(name, None):
                address = info[4][0]
                if address:
                    ips.add(address)
        except OSError:
            continue
    return ips


def resolve_client_ip(request: Request) -> str:
    """Return the caller IP.

    ``X-Forwarded-For`` is used only when the direct peer is listed in
    ``TRUSTED_PROXY_IPS`` or resolves from ``TRUSTED_PROXY_HOSTS``. Otherwise
    the socket address is used, so a visitor cannot pick their own rate-limit
    bucket by sending a forwarded header.
    """
    peer = ""
    if request.client is not None:
        peer = (request.client.host or "").strip()
    if peer and peer in _trusted_proxy_ips():
        forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        if forwarded:
            return forwarded
    return peer or "unknown"
