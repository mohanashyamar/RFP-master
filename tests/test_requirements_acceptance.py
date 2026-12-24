"""§11-style acceptance scenarios for multi-org platform."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from local_rag.org.context import set_active_org_id
from local_rag.project.loader import save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.workspace.operations import add_node
from local_rag.workspace.org import create_organization
from local_rag.workspace.schema import NODE_COLLECTION
from tests.http_auth import install_api_keys, org_headers


@pytest.fixture
def acceptance_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    install_api_keys(monkeypatch, "org-a", "org-b")
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    save_manifest(new_project_manifest("lib-a"))
    _, _, root = create_organization(display_name="Org", org_id="org-a")
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Lib",
        parent_id=root.id,
        project_id="lib-a",
    )
    set_active_org_id("org-a")
    yield TestClient(app)


def test_empty_org_search_returns_200(acceptance_env: TestClient) -> None:
    from unittest.mock import patch

    with patch(
        "api.routes.org_query.run_org_search",
        return_value={"status": "empty_kb", "results": [], "org_id": "org-a"},
    ):
        r = acceptance_env.post(
            "/api/organizations/org-a/search",
            json={"query": "anything", "max_results": 3},
            headers=org_headers("org-a"),
        )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] in ("empty_kb", "no_match", "ok")


def test_org_search_rejects_foreign_scope(acceptance_env: TestClient) -> None:
    _, _, root_b = create_organization(display_name="B", org_id="org-b")
    r = acceptance_env.post(
        "/api/organizations/org-a/search",
        json={"query": "x", "scope_node_id": root_b.id, "max_results": 3},
        headers=org_headers("org-a"),
    )
    assert r.status_code == 403


def test_list_organizations_includes_runtime_fields(acceptance_env: TestClient) -> None:
    from tests.http_auth import admin_headers

    r = acceptance_env.get("/api/organizations", headers=admin_headers())
    assert r.status_code == 200
    org = next(o for o in r.json()["organizations"] if o["id"] == "org-a")
    assert "query_allowed" in org
    assert "warm_mode" in org
    assert "chunk_count" not in org


def test_list_organizations_does_not_call_chroma_stats(
    acceptance_env: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def _track(org_id: str) -> dict[str, int]:
        calls.append(org_id)
        return {"chunk_count": 99, "collection_count": 1}

    monkeypatch.setattr("api.routes.organizations.org_chunk_stats", _track)
    from tests.http_auth import admin_headers

    r = acceptance_env.get("/api/organizations", headers=admin_headers())
    assert r.status_code == 200
    assert calls == []
