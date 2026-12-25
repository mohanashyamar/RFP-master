"""API tests for project start/stop/runtime-status."""

from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from api.deps.org_scope import require_project_member_in_org
from api.main import app
from tests.http_auth import admin_headers, install_api_keys

client = TestClient(app)


def _allow_project(project_id: str) -> str:
    return project_id


@pytest.fixture
def allow_project_in_org(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    install_api_keys(monkeypatch, "org-a")
    app.dependency_overrides[require_project_member_in_org] = _allow_project
    yield
    app.dependency_overrides.pop(require_project_member_in_org, None)


def test_start_returns_200(allow_project_in_org: None) -> None:
    mock_registry = MagicMock()
    mock_registry.is_running.return_value = False
    mock_registry.start.return_value = True
    with patch("api.routes.project_runtime.load_manifest", return_value=MagicMock(), autospec=True), patch(
        "api.routes.project_runtime.get_registry",
        return_value=mock_registry,
        autospec=True,
    ):
        r = client.post("/api/projects/demo/start", headers=admin_headers())
    assert r.status_code == 200
    assert r.json()["status"] == "started"
    assert r.json()["project_id"] == "demo"


def test_start_already_running_returns_409(allow_project_in_org: None) -> None:
    mock_registry = MagicMock()
    mock_registry.is_running.return_value = True
    with patch("api.routes.project_runtime.load_manifest", return_value=MagicMock(), autospec=True), patch(
        "api.routes.project_runtime.get_registry",
        return_value=mock_registry,
        autospec=True,
    ):
        r = client.post("/api/projects/demo/start", headers=admin_headers())
    assert r.status_code == 409


def test_stop_not_running_returns_404(allow_project_in_org: None) -> None:
    mock_registry = MagicMock()
    mock_registry.stop.return_value = False
    with patch("api.routes.project_runtime.get_registry", return_value=mock_registry, autospec=True):
        r = client.post("/api/projects/demo/stop", headers=admin_headers())
    assert r.status_code == 404


def test_runtime_status_running(allow_project_in_org: None) -> None:
    mock_registry = MagicMock()
    mock_registry.runtime_status.return_value = {
        "running": True,
        "chunk_count": 42,
        "embedding_model": "e5",
        "db_path": "projects/demo/vector_db",
        "collection_name": "demo_kb",
        "cache_warning": False,
    }
    with patch("api.routes.project_runtime.get_registry", return_value=mock_registry, autospec=True):
        r = client.get("/api/projects/demo/runtime-status", headers=admin_headers())
    assert r.status_code == 200
    body = r.json()
    assert body["running"] is True
    assert body["chunk_count"] == 42


def test_list_projects_includes_running_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    install_api_keys(monkeypatch, "org-a")
    with patch("api.routes.projects.list_projects", return_value=["demo"], autospec=True), patch(
        "api.routes.projects.load_manifest",
        autospec=True,
    ) as mock_load, patch(
        "local_rag.project.context.get_active_project_id",
        return_value="demo",
        autospec=True,
    ), patch(
        "api.services.project_runtime.get_registry",
        autospec=True,
    ) as mock_get_reg:
        manifest = MagicMock()
        manifest.project_id = "demo"
        manifest.display_name = "Demo"
        manifest.embedding = {"model": "BAAI/bge-m3"}
        manifest.status = "ready"
        mock_load.return_value = manifest
        mock_get_reg.return_value.list_running.return_value = ["demo"]
        r = client.get("/api/projects", headers=admin_headers())
    assert r.status_code == 200
    assert r.json()["running_project_ids"] == ["demo"]
