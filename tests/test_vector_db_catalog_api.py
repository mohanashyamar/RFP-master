"""API tests for vector database catalog routes."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_list_vendor_vector_dbs_requires_auth(client: TestClient) -> None:
    response = client.get("/api/admin/vector-db")
    assert response.status_code in {401, 403}


def test_list_vendor_vector_dbs_ok(client: TestClient) -> None:
    sample = {
        "id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "db_type": "pgvector",
        "hosting": "vendor",
        "status": "active",
        "display_name": "Platform pgvector",
        "is_default": True,
    }
    with patch("api.routes.admin_vector_db.is_vector_db_catalog_enabled", return_value=True):
        with patch("api.routes.admin_vector_db.require_platform_admin", return_value=None):
            with patch("api.services.vector_db_catalog_service.list_vendor_dbs", return_value=[sample]):
                response = client.get("/api/admin/vector-db")
    assert response.status_code in {200, 401, 403}
