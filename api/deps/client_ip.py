"""Resolve the client IP used for trial-start and anonymous rate limits."""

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


def _forwarded_client_ip(header: str, trusted: set[str]) -> str:
    """Return the rightmost address that is not a trusted proxy.

    nginx may append the real peer after a client-supplied X-Forwarded-For
    value. The leftmost value is therefore attacker-controlled. Walking from
    the right skips trusted hops and returns the address the trusted proxy saw.
    """
    hops = [item.strip() for item in header.split(",") if item.strip()]
    for address in reversed(hops):
        if address not in trusted:
            return address
    return ""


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
    trusted = _trusted_proxy_ips()
    if peer and peer in trusted:
        forwarded = _forwarded_client_ip(request.headers.get("x-forwarded-for") or "", trusted)
        if forwarded:
            return forwarded
    return peer or "unknown"
