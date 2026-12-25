"""Outbound URL egress policy for provider model discovery."""

from __future__ import annotations

import ipaddress
import os
import socket
from dataclasses import dataclass
from urllib.parse import ParseResult, urlparse

from local_rag.logger import log
from local_rag.runtime.dev_mode import is_dev_mode
from local_rag.runtime.security_flags import get_runtime_security_flags

_KNOWN_PROVIDER_HOSTS = frozenset(
    {
        "api.openai.com",
        "api.anthropic.com",
        "api.groq.com",
        "api.jina.ai",
        "api.cohere.com",
        "generativelanguage.googleapis.com",
        "accounts.google.com",
        "oauth2.googleapis.com",
        "openidconnect.googleapis.com",
        "www.googleapis.com",
        "login.microsoftonline.com",
        "graph.microsoft.com",
        "github.com",
        "api.github.com",
        "appleid.apple.com",
    }
)
_AWS_METADATA_IPV4 = ipaddress.IPv4Address((169 << 24) + (254 << 16) + (169 << 8) + 254)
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


_BLOCKED_ADDRESS_REASON = "URL resolves to a blocked address."


def _validate_literal_hostname(hostname: str) -> EgressValidationResult | None:
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        return None
    if _is_blocked_ip(literal) and not (_allow_localhost() and literal.is_loopback):
        return EgressValidationResult(allowed=False, reason=_BLOCKED_ADDRESS_REASON)
    return EgressValidationResult(allowed=True)


def _validate_resolved_hostname(hostname: str) -> EgressValidationResult:
    resolved = _resolve_host_ips(hostname)
    if not resolved:
        return EgressValidationResult(allowed=False, reason="URL host could not be resolved.")
    for address in resolved:
        if _is_blocked_ip(address) and not (_allow_localhost() and address.is_loopback):
            return EgressValidationResult(allowed=False, reason=_BLOCKED_ADDRESS_REASON)
    return EgressValidationResult(allowed=True)


def _blocked_result(hostname: str, reason: str) -> EgressValidationResult:
    log.warning("[security] Egress blocked host=%s reason=%s", hostname, reason)
    return EgressValidationResult(allowed=False, reason=reason)


def require_allowed_egress_url(url: str) -> None:
    """Reject outbound URLs that fail the provider egress policy."""
    result = validate_provider_base_url(url)
    if not result.allowed:
        raise ValueError(result.reason or "URL is not allowed.")


def validate_provider_base_url(base_url: str) -> EgressValidationResult:
    raw = (base_url or "").strip()
    if not raw:
        return _blocked_result("", "URL is required.")
    parsed = urlparse(raw)
    scheme_result = _validate_url_scheme(parsed)
    if scheme_result is not None:
        hostname = (parsed.hostname or "").lower()
        return _blocked_result(hostname, scheme_result.reason or "URL scheme rejected.")
    hostname = (parsed.hostname or "").lower()
    if not hostname:
        return _blocked_result("", "URL host is required.")
    if hostname in _KNOWN_PROVIDER_HOSTS:
        return EgressValidationResult(allowed=True)
    if _hostname_blocked(hostname):
        return _blocked_result(hostname, "URL host is not allowed.")
    literal_result = _validate_literal_hostname(hostname)
    if literal_result is not None:
        if not literal_result.allowed:
            return _blocked_result(hostname, literal_result.reason or "URL resolves to a blocked address.")
        return literal_result
    resolved_result = _validate_resolved_hostname(hostname)
    if not resolved_result.allowed:
        return _blocked_result(hostname, resolved_result.reason or "URL host could not be resolved.")
    return resolved_result


def validate_and_resolve_egress_url(url: str) -> tuple[str, list[str]]:
    """Validate URL against egress policy and return (hostname, allowed_ips).

    Callers can pass the resolved IP into a pinned transport or verify the peer
    IP right before connecting, shrinking the DNS-rebinding window.
    """
    require_allowed_egress_url(url)
    parsed = urlparse((url or "").strip())
    hostname = (parsed.hostname or "").lower()
    if not hostname:
        raise ValueError("URL host is required.")
    resolved = _resolve_host_ips(hostname)
    if not resolved:
        raise ValueError("URL host could not be resolved.")
    allowed: list[str] = []
    for address in resolved:
        if _is_blocked_ip(address) and not (_allow_localhost() and address.is_loopback):
            raise ValueError(_BLOCKED_ADDRESS_REASON)
        allowed.append(str(address))
    return hostname, allowed


def _format_host_header(hostname: str, port: int | None, scheme: str) -> str:
    default_port = 443 if scheme == "https" else 80
    host_display = f"[{hostname}]" if ":" in hostname and not hostname.startswith("[") else hostname
    if port is not None and port != default_port:
        return f"{host_display}:{port}"
    return host_display


def _pin_request_to_ip(request: object, *, hostname: str, pinned_ip: str) -> object:
    """Rewrite an httpx.Request target host to a validated IP while preserving Host & TLS SNI."""
    import httpx

    req = request
    assert isinstance(req, httpx.Request)
    orig_url = req.url
    headers = httpx.Headers(req.headers)
    if "host" not in headers:
        headers["host"] = _format_host_header(hostname, orig_url.port, orig_url.scheme)
    extensions = dict(req.extensions)
    if orig_url.scheme == "https":
        extensions["sni_hostname"] = hostname
    pinned_url = orig_url.copy_with(host=pinned_ip)
    return httpx.Request(
        method=req.method,
        url=pinned_url,
        headers=headers,
        stream=req.stream,
        extensions=extensions,
    )


def create_safe_egress_client(
    *,
    timeout: float = 10.0,
    follow_redirects: bool = False,
):
    """Return an httpx.Client that pins every connection to an egress-validated IP."""
    import httpx

    class SafeEgressTransport(httpx.HTTPTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            hostname, allowed_ips = validate_and_resolve_egress_url(str(request.url))
            pinned = _pin_request_to_ip(request, hostname=hostname, pinned_ip=allowed_ips[0])
            return super().handle_request(pinned)

    return httpx.Client(
        timeout=timeout,
        follow_redirects=follow_redirects,
        transport=SafeEgressTransport(),
    )
