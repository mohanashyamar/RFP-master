"""Shared fixtures and guardrails for real-stack integration tests."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Automatically tag every test under tests/integration/ with @pytest.mark.integration."""
    for item in items:
        if "/tests/integration/" in str(item.fspath).replace("\\", "/"):
            item.add_marker(pytest.mark.integration)


@pytest.fixture
def jwt_secret_env(monkeypatch: pytest.MonkeyPatch) -> str:
    """Configure a deterministic high-entropy JWT signing secret for real token tests."""
    secret = "integration-test-jwt-secret-key-at-least-32-bytes-long!"
    monkeypatch.setenv("JWT_SECRET_KEY", secret)
    monkeypatch.setenv("JWT_ACCESS_EXPIRE_MINUTES", "15")
    return secret


@pytest.fixture
def real_api_client() -> Iterator[TestClient]:
    """Return a TestClient bound to the real FastAPI app with its full middleware stack."""
    from api.main import app

    client = TestClient(app, raise_server_exceptions=False)
    try:
        yield client
    finally:
        client.close()
