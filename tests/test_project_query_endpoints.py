"""API tests for per-project search and generate."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from api.deps.org_scope import require_project_reader_in_org
from tests.http_auth import admin_headers, install_api_keys
from api.main import app

client = TestClient(app)


def _allow_project(project_id: str) -> str:
    return project_id


def test_search_running_project_uses_registry_path(monkeypatch) -> None:
    install_api_keys(monkeypatch, "org-a")
    app.dependency_overrides[require_project_reader_in_org] = _allow_project
    with patch(
        "api.routes.project_query.run_project_search",
        return_value={"query": "q", "results": [], "total_found": 0, "status": "ok"},
    ) as mock_search:
        r = client.post(
            "/api/projects/demo/search",
            json={"query": "hello", "max_results": 5},
            headers=admin_headers(),
        )
    assert r.status_code == 200
    mock_search.assert_called_once()
    app.dependency_overrides.pop(require_project_reader_in_org, None)


def test_generate_delegates_to_service(monkeypatch) -> None:
    install_api_keys(monkeypatch, "org-a")
    app.dependency_overrides[require_project_reader_in_org] = _allow_project
    with patch(
        "api.routes.project_query.run_project_generate",
        new_callable=AsyncMock,
        return_value={"question": "q", "answer": "a", "results": [], "status": "ok"},
    ) as mock_gen:
        r = client.post(
            "/api/projects/demo/generate",
            json={"question": "what is security?", "max_results": 5},
            headers=admin_headers(),
        )
    assert r.status_code == 200
    mock_gen.assert_awaited_once()
    app.dependency_overrides.pop(require_project_reader_in_org, None)
