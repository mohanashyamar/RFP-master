"""Resolve caller IP behind trusted reverse proxies."""

from __future__ import annotations

import ipaddress
import os
import socket

from fastapi import Request

_IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


def _trusted_proxies() -> tuple[set[str], list[_IPNetwork]]:
    """Return exact trusted proxy IPs and CIDR networks from env vars."""
    exact_ips: set[str] = set()
    networks: list[_IPNetwork] = []
    for item in os.getenv("TRUSTED_PROXY_IPS", "").split(","):
        raw = item.strip()
        if not raw:
            continue
        if "/" in raw:
            try:
                networks.append(ipaddress.ip_network(raw, strict=False))
            except ValueError:
                continue
        else:
            exact_ips.add(raw)

    for host in os.getenv("TRUSTED_PROXY_HOSTS", "").split(","):
        name = host.strip()
        if not name:
            continue
        try:
            for info in socket.getaddrinfo(name, None):
                address = info[4][0]
                if address:
                    exact_ips.add(address)
        except OSError:
            continue
    return exact_ips, networks


def _is_trusted(address: str, exact_ips: set[str], networks: list[_IPNetwork]) -> bool:
    if address in exact_ips:
        return True
    if not networks:
        return False
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(parsed in net for net in networks)


def _forwarded_client_ip(
    header: str,
    exact_ips: set[str],
    networks: list[_IPNetwork],
) -> str:
    """Return the rightmost address that is not a trusted proxy.

    nginx appends the real peer after any client-supplied X-Forwarded-For value.
    The leftmost value is therefore attacker-controlled. Walking from the right
    skips trusted hops (exact IPs, resolved hostnames, or trusted CIDRs) and
    returns the first untrusted client address.
    """
    hops = [item.strip() for item in header.split(",") if item.strip()]
    for address in reversed(hops):
        if not _is_trusted(address, exact_ips, networks):
            return address
    return ""


def resolve_client_ip(request: Request) -> str:
    """Return the caller IP.

    X-Forwarded-For is used only when the direct peer is listed in
    TRUSTED_PROXY_IPS (exact IP or CIDR) or resolves from TRUSTED_PROXY_HOSTS.
    Otherwise the socket address is used, so a visitor cannot pick their own
    rate-limit bucket by sending a forwarded header.
    """
    peer = ""
    if request.client is not None:
        peer = (request.client.host or "").strip()
    exact_ips, networks = _trusted_proxies()
    if peer and _is_trusted(peer, exact_ips, networks):
        forwarded = _forwarded_client_ip(
            request.headers.get("x-forwarded-for") or "",
            exact_ips,
            networks,
        )
        if forwarded:
            return forwarded
    return peer or "unknown"
