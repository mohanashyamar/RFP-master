"""Outbound URL egress policy for provider model discovery."""

from __future__ import annotations

import ipaddress
import os
import socket
from dataclasses import dataclass
from urllib.parse import ParseResult, urlparse

from local_rag.runtime.dev_mode import is_dev_mode
from local_rag.runtime.security_flags import get_runtime_security_flags

_KNOWN_PROVIDER_HOSTS = frozenset(
    {
        "api.openai.com",
        "api.anthropic.com",
        "api.groq.com",
        "generativelanguage.googleapis.com",
    }
)
_AWS_METADATA_IPV4 = ipaddress.ip_address("169.254.169.254")
_BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "metadata.google.internal",
        "metadata.google",
    }
)


@dataclass(frozen=True)
class EgressValidationResult:
    allowed: bool
    reason: str | None = None


def _env_bool(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes"}


def _allow_localhost() -> bool:
    if _env_bool("PROVIDER_EGRESS_ALLOW_LOCALHOST"):
        return True
    return is_dev_mode()


def _allow_http() -> bool:
    if _env_bool("PROVIDER_EGRESS_ALLOW_HTTP"):
        return True
    flags = get_runtime_security_flags()
    return flags.dev_mode or flags.profile_name in {"dev", "development", "test", "testing", "local"}


def _is_blocked_ip(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return bool(
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address == _AWS_METADATA_IPV4
    )


def _hostname_blocked(hostname: str) -> bool:
    host = hostname.strip().lower().rstrip(".")
    if not host:
        return True
    if host in _BLOCKED_HOSTNAMES:
        return True
    if host.endswith(".localhost"):
        return True
    if host == "127.0.0.1" or host.startswith("127."):
        return not _allow_localhost()
    if host in {"::1", "0.0.0.0"}:
        return not _allow_localhost()
    return False


def _resolve_host_ips(hostname: str) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    try:
        infos = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return []
    addresses: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        ip_value = sockaddr[0]
        try:
            addresses.append(ipaddress.ip_address(ip_value))
        except ValueError:
            continue
    return addresses


def _validate_url_scheme(parsed: ParseResult) -> EgressValidationResult | None:
    if parsed.scheme not in {"http", "https"}:
        return EgressValidationResult(allowed=False, reason="Only http and https URLs are allowed.")
    if parsed.scheme == "http" and not _allow_http():
        return EgressValidationResult(allowed=False, reason="HTTP is not allowed in this environment.")
    return None


def _validate_literal_hostname(hostname: str) -> EgressValidationResult | None:
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        return None
    if _is_blocked_ip(literal) and not (_allow_localhost() and literal.is_loopback):
        return EgressValidationResult(allowed=False, reason="URL resolves to a blocked address.")
    return EgressValidationResult(allowed=True)


def _validate_resolved_hostname(hostname: str) -> EgressValidationResult:
    resolved = _resolve_host_ips(hostname)
    if not resolved:
        return EgressValidationResult(allowed=False, reason="URL host could not be resolved.")
    for address in resolved:
        if _is_blocked_ip(address) and not (_allow_localhost() and address.is_loopback):
            return EgressValidationResult(allowed=False, reason="URL resolves to a blocked address.")
    return EgressValidationResult(allowed=True)


def validate_provider_base_url(base_url: str) -> EgressValidationResult:
    raw = (base_url or "").strip()
    if not raw:
        return EgressValidationResult(allowed=False, reason="URL is required.")
    parsed = urlparse(raw)
    scheme_result = _validate_url_scheme(parsed)
    if scheme_result is not None:
        return scheme_result
    hostname = (parsed.hostname or "").lower()
    if not hostname:
        return EgressValidationResult(allowed=False, reason="URL host is required.")
    if hostname in _KNOWN_PROVIDER_HOSTS:
        return EgressValidationResult(allowed=True)
    if _hostname_blocked(hostname):
        return EgressValidationResult(allowed=False, reason="URL host is not allowed.")
    literal_result = _validate_literal_hostname(hostname)
    if literal_result is not None:
        return literal_result
    return _validate_resolved_hostname(hostname)
