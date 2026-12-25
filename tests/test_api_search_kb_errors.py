"""API /api/search requires org scope and maps org KB errors."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from local_rag.workspace.org import create_organization


def _search_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from api.routes import search

    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.workspace.loader import clear_workspace_cache, workspace_path

    if workspace_path().is_file():
        workspace_path().unlink()
    clear_workspace_cache()
    create_organization(display_name="Org", org_id="org-a")
    app = FastAPI()
    app.include_router(search.router)
    return TestClient(app)


def test_search_without_org_header_returns_410(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _search_client(tmp_path, monkeypatch)
    response = client.post("/api/search", json={"query": "test query"})
    assert response.status_code == 410
    assert "organization" in response.json()["detail"].lower()


def test_search_empty_kb_status_in_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _search_client(tmp_path, monkeypatch)
    with (
        patch("api.deps.org_request.assert_caller_may_access_org", autospec=True),
        patch("api.deps.org_request.require_org_reader", autospec=True),
        patch("api.deps.org_request.require_org_structure_complete", autospec=True),
        patch("api.services.org_query.run_org_search", autospec=True) as mock_search,
    ):
        mock_search.return_value = {
            "status": "empty_kb",
            "message": "All scoped collections are empty.",
            "results": [],
            "metadata": {},
        }
        response = client.post(
            "/api/search",
            json={"query": "test query"},
            headers={"X-Org-Id": "org-a"},
        )
    assert response.status_code == 200
    assert response.json()["status"] == "empty_kb"


def test_search_kb_not_ready_status_in_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _search_client(tmp_path, monkeypatch)
    with (
        patch("api.deps.org_request.assert_caller_may_access_org", autospec=True),
        patch("api.deps.org_request.require_org_reader", autospec=True),
        patch("api.deps.org_request.require_org_structure_complete", autospec=True),
        patch("api.services.org_query.run_org_search", autospec=True) as mock_search,
    ):
        mock_search.return_value = {
            "status": "kb_not_ready",
            "message": "Knowledge base is not ready.",
            "results": [],
            "metadata": {},
        }
        response = client.post(
            "/api/search",
            json={"query": "test query"},
            headers={"X-Org-Id": "org-a"},
        )
    assert response.status_code == 200
    assert response.json()["status"] == "kb_not_ready"
