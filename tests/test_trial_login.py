"""Trial login identity, read-only enforcement, and route guards."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

from api.deps.client_ip import resolve_client_ip
from api.middleware.trial_readonly import trial_request_allowed
from api.routes import auth_trial
from local_rag.security.trial_access import (
    is_trial_email,
    is_trial_user,
    trial_login_enabled,
    trial_minutes_remaining,
)


def test_trial_email_marker_accepts_only_generated_addresses() -> None:
    assert is_trial_email("trial-" + ("a" * 32) + "@trial.invalid")
    assert not is_trial_email("admin@example.test")
    assert not is_trial_email("trial-short@trial.invalid")


def test_trial_user_requires_password_login_disabled() -> None:
    email = "trial-" + ("b" * 32) + "@trial.invalid"
    assert is_trial_user(SimpleNamespace(email=email, password_login_enabled=False))
    assert not is_trial_user(SimpleNamespace(email=email, password_login_enabled=True))


def test_trial_minutes_remaining_stops_at_the_original_deadline() -> None:
    from datetime import UTC, datetime, timedelta

    now = datetime(2026, 12, 24, 8, 0, tzinfo=UTC)
    assert trial_minutes_remaining(now + timedelta(minutes=12, seconds=30), now=now) == 12
    assert trial_minutes_remaining(now + timedelta(seconds=45), now=now) == 0
    assert trial_minutes_remaining(now - timedelta(minutes=1), now=now) == 0


def test_trial_login_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TRIAL_LOGIN_ENABLED", raising=False)
    assert trial_login_enabled() is False


def test_trial_readonly_allows_search_and_blocks_writes() -> None:
    assert trial_request_allowed("GET", "/api/projects/rag-studio-demo/ingest/files")
    assert trial_request_allowed("POST", "/api/projects/rag-studio-demo/search")
    assert trial_request_allowed("POST", "/api/projects/rag-studio-demo/generate/stream")
    assert trial_request_allowed("POST", "/api/organizations/rag-studio-demo/query")
    assert trial_request_allowed("POST", "/api/auth/logout")
    assert not trial_request_allowed("POST", "/api/projects/rag-studio-demo/ingest/upload")
    assert not trial_request_allowed("DELETE", "/api/projects/rag-studio-demo")
    assert not trial_request_allowed("PUT", "/api/config")
    assert not trial_request_allowed("POST", "/api/organizations/rag-studio-demo/invitations")


def _request(peer: str, forwarded: str | None = None) -> Request:
    headers = []
    if forwarded:
        headers.append((b"x-forwarded-for", forwarded.encode("ascii")))
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/auth/trial",
        "headers": headers,
        "client": (peer, 1234),
    }
    return Request(scope)


def test_client_ip_ignores_forwarded_header_without_trusted_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)
    assert resolve_client_ip(_request("203.0.113.8", "198.51.100.2")) == "203.0.113.8"


def test_client_ip_uses_forwarded_header_from_trusted_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.2")
    assert resolve_client_ip(_request("10.0.0.2", "198.51.100.2, 10.0.0.2")) == "198.51.100.2"


def test_client_ip_uses_address_appended_by_trusted_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "10.0.0.2")
    assert resolve_client_ip(_request("10.0.0.2", "198.51.100.23, 203.0.113.9")) == "203.0.113.9"


def test_client_ip_uses_forwarded_header_from_trusted_proxy_host(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)
    monkeypatch.setenv("TRUSTED_PROXY_HOSTS", "ui")
    monkeypatch.setattr(
        "api.deps.client_ip.socket.getaddrinfo",
        lambda host, _port: [(None, None, None, None, ("10.0.0.2", 0))] if host == "ui" else [],
    )
    assert resolve_client_ip(_request("10.0.0.2", "198.51.100.2, 10.0.0.2")) == "198.51.100.2"


def _trial_client() -> TestClient:
    app = FastAPI()
    app.include_router(auth_trial.router)
    return TestClient(app)


def test_trial_status_reports_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TRIAL_LOGIN_ENABLED", raising=False)
    response = _trial_client().get("/api/auth/trial")
    assert response.status_code == 200
    assert response.json() == {"enabled": False, "org_id": None}


def test_trial_start_rejected_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TRIAL_LOGIN_ENABLED", raising=False)
    response = _trial_client().post("/api/auth/trial")
    assert response.status_code == 404
    assert "not enabled" in response.json()["detail"]


def test_trial_start_returns_session_without_a_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRIAL_LOGIN_ENABLED", "true")
    fake_user = SimpleNamespace(id="user-trial")
    tokens = SimpleNamespace(
        access_token="access",
        refresh_token="refresh",
        token_type="bearer",
        expires_in=900,
    )
    with (
        patch("api.routes.auth._ensure_identity_ready", autospec=True),
        patch("api.services.trial_login.ensure_demo_workspace", autospec=True),
        patch("api.services.trial_login.create_user_without_password", return_value=fake_user, autospec=True) as create_user,
        patch("api.routes.auth._issue_token_pair", return_value=tokens, autospec=True),
        patch(
            "api.services.trial_login.check_rate_limit",
            return_value=SimpleNamespace(limited=False, unavailable=False),
            autospec=True,
        ),
    ):
        response = _trial_client().post("/api/auth/trial")
    assert response.status_code == 200
    body = response.json()
    assert body["access_token"] == "access"
    assert body["is_trial"] is True
    assert body["org_id"] == "rag-studio-demo"
    assert "password" not in body
    created_email = create_user.call_args.args[0]
    assert created_email.startswith("trial-")
    assert created_email.endswith("@trial.invalid")


def test_trial_start_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRIAL_LOGIN_ENABLED", "true")
    with (
        patch("api.routes.auth._ensure_identity_ready", autospec=True),
        patch(
            "api.services.trial_login.check_rate_limit",
            return_value=SimpleNamespace(limited=True, unavailable=False),
            autospec=True,
        ),
    ):
        response = _trial_client().post("/api/auth/trial")
    assert response.status_code == 429
    assert "Wait a minute" in response.json()["detail"]
