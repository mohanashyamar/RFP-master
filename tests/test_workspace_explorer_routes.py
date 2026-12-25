"""Workspace explorer route contract tests."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from local_rag.workspace.org import create_organization
from tests.http_auth import install_api_keys, org_headers


@pytest.fixture(autouse=True)
def _auth_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    install_api_keys(monkeypatch, "org-a")


@pytest.fixture
def org_a(monkeypatch: pytest.MonkeyPatch) -> str:
    install_api_keys(monkeypatch, "org-a")
    try:
        create_organization(display_name="Org A", org_id="org-a")
    except ValueError:
        pass
    return "org-a"


def test_workspace_explorer_requires_org_context() -> None:
    response = TestClient(app).get(
        "/api/workspace/explorer",
        params={"scope_node_id": "root"},
        headers=org_headers(),
    )
    assert response.status_code == 400
    assert "Organization scope is required" in response.text


def test_workspace_explorer_returns_payload(org_a: str) -> None:
    with (
        patch("local_rag.workspace.org.assert_scope_in_org", autospec=True) as mock_scope,
        patch("api.routes.workspace.list_scope_documents", autospec=True) as mock_list,
    ):
        mock_list.return_value = {
            "scope_node_id": "root",
            "page": 1,
            "page_size": 25,
            "total": 1,
            "items": [{"project_id": "p1", "source": "A.pdf", "chunk_count": 4}],
        }
        response = TestClient(app).get(
            "/api/workspace/explorer",
            params={"scope_node_id": "root", "org_id": org_a},
            headers=org_headers(org_a),
        )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["source"] == "A.pdf"
    mock_scope.assert_called_once_with("root", org_a)
    mock_list.assert_called_once()


def test_workspace_explorer_rejects_cross_org_scope(org_a: str) -> None:
    with patch(
        "local_rag.workspace.org.assert_scope_in_org",
        side_effect=ValueError("scope mismatch"),
        autospec=True,
    ):
        response = TestClient(app).get(
            "/api/workspace/explorer",
            params={"scope_node_id": "wrong", "org_id": org_a},
            headers=org_headers(org_a),
        )
    assert response.status_code == 400
    assert "Request could not be processed." in response.text


def test_workspace_explorer_rejects_filter_outside_scope(org_a: str) -> None:
    with (
        patch("local_rag.workspace.org.assert_scope_in_org", autospec=True),
        patch(
            "api.routes.workspace.list_scope_documents",
            side_effect=ValueError("Collection 'proposals' is outside the selected organization scope."),
            autospec=True,
        ),
    ):
        response = TestClient(app).get(
            "/api/workspace/explorer",
            params={
                "scope_node_id": "root",
                "org_id": org_a,
                "filter_project_id": "proposals",
            },
            headers=org_headers(org_a),
        )
    assert response.status_code == 400
    assert "Request could not be processed." in response.text


def test_workspace_explorer_delete_requires_org_context() -> None:
    response = TestClient(app).delete(
        "/api/workspace/explorer/documents",
        params={"project_id": "p1", "source": "a.pdf"},
        headers=org_headers(),
    )
    assert response.status_code == 400
    assert "Organization scope is required" in response.text


def test_workspace_explorer_delete_returns_payload(org_a: str) -> None:
    with (
        patch("local_rag.org.isolation.assert_project_in_org", autospec=True),
        patch("api.routes.workspace.delete_scope_document", autospec=True) as mock_delete,
    ):
        mock_delete.return_value = {
            "org_id": org_a,
            "project_id": "p1",
            "source": "A.pdf",
            "deleted_chunks": 4,
            "removed_upload": False,
        }
        response = TestClient(app).delete(
            "/api/workspace/explorer/documents",
            params={"project_id": "p1", "source": "A.pdf", "org_id": org_a},
            headers=org_headers(org_a),
        )
    assert response.status_code == 200
    body = response.json()
    assert body["deleted_chunks"] == 4
    mock_delete.assert_called_once()


def test_workspace_explorer_facets_returns_payload(org_a: str) -> None:
    with (
        patch("local_rag.workspace.org.assert_scope_in_org", autospec=True),
        patch("api.routes.workspace.list_scope_facets", autospec=True) as mock_list,
    ):
        mock_list.return_value = {
            "scope_node_id": "root",
            "facets": {"project_id": [{"value": "p1", "count": 2}]},
        }
        response = TestClient(app).get(
            "/api/workspace/explorer/facets",
            params={"scope_node_id": "root", "org_id": org_a},
            headers=org_headers(org_a),
        )
    assert response.status_code == 200
    body = response.json()
    assert body["facets"]["project_id"][0]["value"] == "p1"
    mock_list.assert_called_once()


def test_workspace_structure_requires_authorized_org() -> None:
    response = TestClient(app).get("/api/workspace/structure", headers=org_headers())
    assert response.status_code == 400
    assert "Organization scope is required" in response.text


def test_workspace_structure_node_create_checks_org_access(org_a: str) -> None:
    with (
        patch("api.routes.workspace._assert_org_access_for_node", autospec=True) as mock_auth,
        patch("api.routes.workspace.add_node", autospec=True) as mock_add,
    ):
        mock_add.return_value = (None, type("Node", (), {"id": "node-1", "to_dict": lambda self: {"id": "node-1"}})())
        response = TestClient(app).post(
            "/api/workspace/structure/nodes",
            json={"type": "collection", "display_name": "Lib", "parent_id": "root-1"},
            params={"org_id": org_a},
            headers=org_headers(org_a),
        )
    assert response.status_code == 200
    assert mock_auth.call_count >= 1
    mock_auth.assert_any_call("root-1")


def test_workspace_generate_stream_resets_org_with_context_token(org_a: str) -> None:
    sentinel_token = object()
    with (
        patch("local_rag.org.context.set_active_org_id", return_value=sentinel_token, autospec=True),
        patch("local_rag.org.context.reset_active_org_id", autospec=True) as mock_reset,
        patch("local_rag.workspace.org.assert_scope_in_org", autospec=True),
        patch("local_rag.workspace.operations.collection_project_ids_for_scope", return_value=["p1"], autospec=True),
        patch("local_rag.index.chroma_filters.build_chroma_where", return_value={"x": 1}, autospec=True),
        patch("api.routes.workspace.prepare_scoped_generate", autospec=True) as mock_prepare,
        patch("api.routes.workspace.stream_scoped_answer", autospec=True) as mock_stream,
    ):
        mock_prepare.return_value = type(
            "Ctx",
            (),
            {
                "retrieval_outcome": type("Retrieval", (), {"metadata": type("Meta", (), {"variant_count": 1, "variant_failures": 0, "candidate_count": 1, "rerank_count": 1, "source_count": 1, "total_ms": 1.0, "top_score": 1.0})()})(),
                "plan": type("Plan", (), {"generator_project_id": "p1", "generator_display_name": "P1"})(),
                "search_outcome": type("SearchOutcome", (), {"status": "ok", "project_ids": ["p1"], "hits": [], "message": ""})(),
            },
        )()
        async def _gen():
            yield "hello"
        mock_stream.return_value = _gen()
        client = TestClient(app)
        response = client.post(
            "/api/workspace/generate/stream",
            params={"org_id": org_a},
            json={"question": "q", "scope_node_id": "root", "max_results": 3},
            headers=org_headers(org_a),
        )
    assert response.status_code == 200
    mock_reset.assert_called_once_with(sentinel_token)
