"""HTTP API tests for Phase 3 org configuration routes."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.deps.admin import require_platform_admin
from api.deps.org_request import require_org_path_reader, require_org_path_settings_admin
from api.main import app


@pytest.fixture
def client() -> TestClient:
    app.dependency_overrides[require_org_path_reader] = lambda: "acme"
    app.dependency_overrides[require_org_path_settings_admin] = lambda: "acme"
    app.dependency_overrides[require_platform_admin] = lambda: None
    with patch("api.middleware.api_key._unauthenticated_mutation_response", return_value=None):
        yield TestClient(app)
    app.dependency_overrides.clear()


def test_get_org_bm25_ok(client: TestClient) -> None:
    payload = {"org_id": "acme", "configured": True, "storage_backend": "s3"}
    with patch("api.routes.org_bm25_config._require_postgres"):
        with patch("api.routes.org_bm25_config.bm25_svc.get_org_bm25", return_value=payload):
            response = client.get("/api/organizations/acme/bm25")
    assert response.status_code == 200
    assert response.json()["storage_backend"] == "s3"


def test_patch_org_telemetry_ok(client: TestClient) -> None:
    payload = {"org_id": "acme", "enabled": True, "otlp_endpoint": "grpc://otel:4317"}
    with patch("api.routes.org_telemetry_config._require_postgres"):
        with patch("api.routes.org_telemetry_config.telemetry_svc.patch_org_telemetry", return_value=payload):
            response = client.patch(
                "/api/organizations/acme/telemetry",
                json={"enabled": True, "otlp_endpoint": "grpc://otel:4317"},
            )
    assert response.status_code == 200
    assert response.json()["enabled"] is True


def test_get_org_retrieval_config_ok(client: TestClient) -> None:
    payload = {
        "org_id": "acme",
        "configured": True,
        "values": {"VECTOR_FETCH_PER_QUERY": "40"},
        "overrides": {"VECTOR_FETCH_PER_QUERY": "40"},
        "platform_defaults": {"VECTOR_FETCH_PER_QUERY": "20"},
    }
    with patch("api.routes.org_retrieval_config._require_postgres"):
        with patch(
            "api.routes.org_retrieval_config.retrieval_svc.get_org_retrieval_config",
            return_value=payload,
        ):
            response = client.get("/api/organizations/acme/retrieval-config")
    assert response.status_code == 200
    assert response.json()["values"]["VECTOR_FETCH_PER_QUERY"] == "40"


def test_patch_org_retrieval_config_ok(client: TestClient) -> None:
    payload = {
        "org_id": "acme",
        "configured": True,
        "values": {"RESCUE_MODE": "on"},
        "overrides": {"RESCUE_MODE": "on"},
        "platform_defaults": {"RESCUE_MODE": "off"},
    }
    with patch("api.routes.org_retrieval_config._require_postgres"):
        with patch(
            "api.routes.org_retrieval_config.retrieval_svc.patch_org_retrieval_config",
            return_value=payload,
        ):
            response = client.patch(
                "/api/organizations/acme/retrieval-config",
                json={"values": {"RESCUE_MODE": "on"}},
            )
    assert response.status_code == 200
    assert response.json()["values"]["RESCUE_MODE"] == "on"


def test_list_org_roles_ok(client: TestClient) -> None:
    payload = {"org_id": "acme", "roles": []}
    with patch("api.routes.org_custom_roles._require_postgres"):
        with patch("api.routes.org_custom_roles.roles_svc.list_roles", return_value=payload):
            response = client.get("/api/organizations/acme/roles")
    assert response.status_code == 200
    assert response.json()["org_id"] == "acme"


def test_get_org_audit_retention_ok(client: TestClient) -> None:
    payload = {
        "org_id": "acme",
        "audit_retention_days": 365,
        "platform_default_days": 365,
        "uses_platform_default": True,
    }
    with patch("api.routes.org_audit_retention._require_postgres"):
        with patch("api.routes.org_audit_retention.audit_svc.get_audit_retention", return_value=payload):
            response = client.get("/api/organizations/acme/audit-retention")
    assert response.status_code == 200
    assert response.json()["audit_retention_days"] == 365


def test_admin_patch_org_bm25_ok(client: TestClient) -> None:
    payload = {"org_id": "acme", "configured": True, "storage_backend": "local"}
    with patch("api.routes.org_bm25_config._require_postgres"):
        with patch("api.routes.org_bm25_config.bm25_svc.patch_org_bm25", return_value=payload):
            response = client.patch(
                "/api/admin/organizations/acme/bm25",
                json={"storage_backend": "local"},
            )
    assert response.status_code == 200
    assert response.json()["storage_backend"] == "local"
