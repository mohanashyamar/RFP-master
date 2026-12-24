"""Organization-level generate endpoints."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from tests.http_auth import install_api_keys, org_headers
from local_rag.workspace.org import create_organization


@pytest.fixture
def org_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    install_api_keys(monkeypatch, "org-a")
    create_organization(display_name="Org", org_id="org-a")
    yield TestClient(app)


def _mock_empty_generate_ctx(mock_ctx) -> None:
    mock_ctx.search_outcome.project_ids = []
    mock_ctx.search_outcome.status = "empty_scope"
    mock_ctx.search_outcome.message = "No collections"
    mock_ctx.search_outcome.hits = []
    mock_ctx.retrieval_outcome.metadata.variant_count = 0
    mock_ctx.retrieval_outcome.metadata.variant_failures = 0
    mock_ctx.retrieval_outcome.metadata.candidate_count = 0
    mock_ctx.retrieval_outcome.metadata.rerank_count = 0
    mock_ctx.retrieval_outcome.metadata.source_count = 0
    mock_ctx.retrieval_outcome.metadata.retrieval_ms = 0.0
    mock_ctx.retrieval_outcome.metadata.rerank_ms = 0.0
    mock_ctx.retrieval_outcome.metadata.total_ms = 0.0
    mock_ctx.retrieval_outcome.metadata.top_score = 0.0
    mock_ctx.retrieval_outcome.metadata.used_rescue = False
    mock_ctx.plan.generator_project_id = None
    mock_ctx.plan.generator_display_name = None


def test_org_generate_empty_scope_returns_structured(org_client: TestClient) -> None:
    with patch("api.services.org_query.prepare_scoped_generate") as mock_prep:
        _mock_empty_generate_ctx(mock_prep.return_value)
        r = org_client.post(
            "/api/organizations/org-a/generate",
            json={"question": "hello", "query": "hello", "max_results": 3},
            headers=org_headers("org-a"),
        )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "empty_scope"
    assert "not found" in (body.get("answer") or "").lower()
