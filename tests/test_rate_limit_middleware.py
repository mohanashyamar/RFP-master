"""General API rate-limit buckets and health-check exemptions."""

from __future__ import annotations

from api.middleware.rate_limit import _rate_limit_identity
from starlette.requests import Request


def _request(headers: dict[str, str], client_host: str = "10.0.0.8") -> Request:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/api/projects",
        "raw_path": b"/api/projects",
        "query_string": b"",
        "headers": [(key.lower().encode("latin-1"), value.encode("latin-1")) for key, value in headers.items()],
        "client": (client_host, 1234),
        "server": ("test", 80),
    }
    return Request(scope)


def test_rate_limit_identity_prefers_api_key() -> None:
    request = _request({"X-API-Key": "org-key", "Authorization": "Bearer user-token"})
    assert _rate_limit_identity(request) == "key:org-key"


def test_rate_limit_identity_uses_bearer_token() -> None:
    request = _request({"Authorization": "Bearer user-token"})
    assert _rate_limit_identity(request) == "bearer:user-token"


def test_rate_limit_identity_uses_forwarded_ip_for_trusted_proxy(monkeypatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.8")
    request = _request({"X-Forwarded-For": "203.0.113.9, 10.0.0.8"})
    assert _rate_limit_identity(request) == "ip:203.0.113.9"


def test_rate_limit_identity_uses_forwarded_ip_for_trusted_proxy_host(monkeypatch) -> None:
    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)
    monkeypatch.setenv("TRUSTED_PROXY_HOSTS", "ui")
    monkeypatch.setattr(
        "api.deps.client_ip.socket.getaddrinfo",
        lambda host, _port: [(None, None, None, None, ("10.0.0.8", 0))] if host == "ui" else [],
    )
    request = _request({"X-Forwarded-For": "203.0.113.9, 10.0.0.8"})
    assert _rate_limit_identity(request) == "ip:203.0.113.9"


def test_rate_limit_identity_ignores_forwarded_ip_from_untrusted_peer(monkeypatch) -> None:
    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)
    monkeypatch.delenv("TRUSTED_PROXY_HOSTS", raising=False)
    request = _request({"X-Forwarded-For": "203.0.113.9"})
    assert _rate_limit_identity(request) == "ip:10.0.0.8"


def test_rate_limit_identity_ignores_spoofed_forwarded_prefix(monkeypatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.8")
    request = _request({"X-Forwarded-For": "198.51.100.23, 203.0.113.9"})
    assert _rate_limit_identity(request) == "ip:203.0.113.9"


def test_general_rate_limit_default_allows_interactive_browsing(monkeypatch) -> None:
    from local_rag.security.rate_limit.policy import RateLimitPolicyKind, policy_for_kind

    monkeypatch.delenv("RATE_LIMIT_PER_MINUTE", raising=False)
    assert policy_for_kind(RateLimitPolicyKind.GENERAL).limit_per_minute == 600


def test_health_paths_are_rate_limit_exempt() -> None:
    from api.middleware.rate_limit import _RATE_LIMIT_EXEMPT_PATHS

    assert "/api/health/live" in _RATE_LIMIT_EXEMPT_PATHS
    assert "/api/health/ready" in _RATE_LIMIT_EXEMPT_PATHS
    assert "/api/health" in _RATE_LIMIT_EXEMPT_PATHS
