"""Unified org query API (/query, /query/stream)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from tests.http_auth import install_api_keys, org_headers
from local_rag.workspace.org import create_organization
from local_rag.workspace.scoped_search import ScopedSearchOutcome, ScopedSearchSummary


@pytest.fixture
def org_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    install_api_keys(monkeypatch, "org-a")
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    create_organization(display_name="Org", org_id="org-a")
    yield TestClient(app)


def _empty_outcome() -> ScopedSearchOutcome:
    return ScopedSearchOutcome(
        status="empty_scope",
        message="No collections",
        hits=[],
        project_ids=[],
        summary=ScopedSearchSummary(0, 0, 0, 0),
    )


def test_org_query_search_only(org_client: TestClient) -> None:
    with patch("api.services.org_query.execute_scoped_search", return_value=_empty_outcome()):
        r = org_client.post(
            "/api/organizations/org-a/query",
            json={"query": "policy", "max_results": 3},
            headers=org_headers("org-a"),
        )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "empty_scope"
    assert body.get("query") == "policy"


def test_org_query_generate_flag(org_client: TestClient) -> None:
    with patch("api.services.org_query.prepare_scoped_generate") as mock_prep:
        ctx = mock_prep.return_value
        ctx.search_outcome.project_ids = []
        ctx.search_outcome.status = "empty_scope"
        ctx.search_outcome.message = "No collections"
        ctx.search_outcome.hits = []
        ctx.retrieval_outcome.metadata.variant_count = 0
        ctx.retrieval_outcome.metadata.variant_failures = 0
        ctx.retrieval_outcome.metadata.candidate_count = 0
        ctx.retrieval_outcome.metadata.rerank_count = 0
        ctx.retrieval_outcome.metadata.source_count = 0
        ctx.retrieval_outcome.metadata.retrieval_ms = 0.0
        ctx.retrieval_outcome.metadata.rerank_ms = 0.0
        ctx.retrieval_outcome.metadata.total_ms = 0.0
        ctx.retrieval_outcome.metadata.top_score = 0.0
        ctx.retrieval_outcome.metadata.used_rescue = False
        ctx.plan.generator_project_id = None
        ctx.plan.generator_display_name = None
        r = org_client.post(
            "/api/organizations/org-a/query",
            json={"query": "hello", "generate": True},
            headers=org_headers("org-a"),
        )
    assert r.status_code == 200
    assert "not found" in (r.json().get("answer") or "").lower()


def test_org_generate_no_collections_returns_structured(org_client: TestClient) -> None:
    with patch("api.services.org_query.prepare_scoped_generate") as mock_prep:
        ctx = mock_prep.return_value
        ctx.search_outcome.project_ids = []
        ctx.search_outcome.status = "empty_scope"
        ctx.search_outcome.message = "No collections"
        ctx.search_outcome.hits = []
        ctx.retrieval_outcome.metadata.variant_count = 0
        ctx.retrieval_outcome.metadata.variant_failures = 0
        ctx.retrieval_outcome.metadata.candidate_count = 0
        ctx.retrieval_outcome.metadata.rerank_count = 0
        ctx.retrieval_outcome.metadata.source_count = 0
        ctx.retrieval_outcome.metadata.retrieval_ms = 0.0
        ctx.retrieval_outcome.metadata.rerank_ms = 0.0
        ctx.retrieval_outcome.metadata.total_ms = 0.0
        ctx.retrieval_outcome.metadata.top_score = 0.0
        ctx.retrieval_outcome.metadata.used_rescue = False
        ctx.plan.generator_project_id = None
        ctx.plan.generator_display_name = None
        r = org_client.post(
            "/api/organizations/org-a/generate",
            json={"query": "hello", "question": "hello", "max_results": 3},
            headers=org_headers("org-a"),
        )
    assert r.status_code == 200
    assert r.json()["status"] == "empty_scope"
