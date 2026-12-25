"""Section 3: Organizations, Tenants & Workspaces hardening tests."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from local_rag.org.isolation import OrgIsolationError
from local_rag.org.storage import org_workspace_dir
from local_rag.workspace.loader import clear_workspace_cache, load_workspace, workspace_path
from local_rag.workspace.operations import add_node, build_structure_response, move_node
from local_rag.workspace.org import create_organization, delete_organization
from local_rag.workspace.schema import NODE_COLLECTION, NODE_DIVISION
from local_rag.workspace.validator import validate_move, validate_workspace_for_org
from tests.http_auth import admin_headers, install_api_keys, org_headers


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.org.storage.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("PROJECT_STORE", "yaml")
    monkeypatch.delenv("ACTIVE_VECTOR_BACKEND", raising=False)
    if workspace_path().is_file():
        workspace_path().unlink()
    clear_workspace_cache()
    install_api_keys(monkeypatch, "org-a", "org-b")
    yield tmp_path
    clear_workspace_cache()


def test_create_org_chroma_unreachable_rolls_back_completely(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ACTIVE_VECTOR_BACKEND", "chroma")
    with (
        patch("local_rag.db.vector_db_catalog_resolve.resolve_catalog_db_type", return_value=None, autospec=True),
        patch(
            "local_rag.vectorstore.chroma_client.provision_org_chroma",
            side_effect=RuntimeError("Chroma unreachable"),
            autospec=True,
        ),
    ):
        resp = TestClient(app).post(
            "/api/organizations",
            json={"display_name": "Broken Org", "org_id": "broken-org"},
            headers=admin_headers(),
        )
    assert resp.status_code == 503
    assert "No partial organization state was kept" in resp.text
    clear_workspace_cache()
    try:
        ws = load_workspace(create_if_missing=False)
        assert ws.organization_by_id("broken-org") is None
        assert not any(n.org_id == "broken-org" for n in ws.nodes)
    except FileNotFoundError:
        pass
    assert not org_workspace_dir("broken-org").exists()


@pytest.mark.parametrize("backend", ["pgvector", "qdrant"])
def test_create_org_skips_chroma_for_dense_backends(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
    backend: str,
) -> None:
    monkeypatch.setenv("ACTIVE_VECTOR_BACKEND", backend)
    with (
        patch("local_rag.db.vector_db_catalog_resolve.resolve_catalog_db_type", return_value=None, autospec=True),
        patch("local_rag.vectorstore.chroma_client.provision_org_chroma", autospec=True) as mock_chroma,
    ):
        resp = TestClient(app).post(
            "/api/organizations",
            json={"display_name": f"Org {backend}", "org_id": f"org-{backend}"},
            headers=admin_headers(),
        )
    assert resp.status_code == 200
    assert resp.json()["organization"]["id"] == f"org-{backend}"
    mock_chroma.assert_not_called()


def test_create_and_patch_org_validation(isolated_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ACTIVE_VECTOR_BACKEND", "pgvector")
    client = TestClient(app)
    r_blank = client.post(
        "/api/organizations",
        json={"display_name": "   ", "org_id": "blank-org"},
        headers=admin_headers(),
    )
    assert r_blank.status_code == 400

    r_profile = client.post(
        "/api/organizations",
        json={"display_name": "Bad Profile", "org_id": "bad-prof", "storage_profile": "invalid_store"},
        headers=admin_headers(),
    )
    assert r_profile.status_code == 400

    create_organization(display_name="Org A", org_id="org-a")
    install_api_keys(monkeypatch, "org-a", "org-b", "does-not-exist")
    with patch("api.routes.organizations.require_org_admin", autospec=True):
        r_patch_bad = client.patch(
            "/api/organizations/org-a",
            json={"storage_profile": "bogus"},
            headers=org_headers("org-a"),
        )
        assert r_patch_bad.status_code == 400

        r_patch_missing = client.patch(
            "/api/organizations/does-not-exist",
            json={"display_name": "Renamed"},
            headers=org_headers("does-not-exist"),
        )
        assert r_patch_missing.status_code == 404


def test_delete_org_on_pgvector_skips_chroma_and_wipes_dense_store(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ACTIVE_VECTOR_BACKEND", "pgvector")
    _, _, root = create_organization(display_name="Org A", org_id="org-a")
    add_node(node_type=NODE_COLLECTION, display_name="Lib A", parent_id=root.id, project_id="lib-a")
    fake_store = MagicMock()
    fake_store.wipe_collection.return_value = 7
    with (
        patch("local_rag.db.vector_db_catalog_resolve.resolve_catalog_db_type", return_value=None, autospec=True),
        patch("local_rag.org.metadata_ops.purge_project_chunks", return_value=7, autospec=True),
        patch("local_rag.index.dense.project_store.open_dense_store_for_project", return_value=fake_store, autospec=True),
        patch("local_rag.vectorstore.chroma_client.purge_org_chroma", autospec=True) as mock_chroma_purge,
    ):
        removed = delete_organization("org-a", hard_projects=True)
    assert removed == ["lib-a"]
    mock_chroma_purge.assert_not_called()
    fake_store.wipe_collection.assert_called_once_with(org_id="org-a")
    assert not org_workspace_dir("org-a").exists()


def test_list_organizations_filters_by_jwt_user_membership(isolated_env: Path) -> None:
    import asyncio
    from api.routes.organizations import list_organizations_api

    create_organization(display_name="Org A", org_id="org-a")
    create_organization(display_name="Org B", org_id="org-b")
    fake_principal = SimpleNamespace(user_id="user-a", is_platform_admin=False)
    fake_snapshot = SimpleNamespace(org_roles={"org-a": "member"})
    with (
        patch("api.routes.organizations.get_request_api_key_scope", return_value=None, autospec=True),
        patch("api.routes.organizations.get_request_principal", return_value=fake_principal, autospec=True),
        patch("api.deps.org_role.get_request_api_key_scope", return_value=None, autospec=True),
        patch("api.deps.org_role.get_request_principal", return_value=fake_principal, autospec=True),
        patch("api.deps.org_role.load_user_scope_snapshot", return_value=fake_snapshot, autospec=True),
    ):
        payload = asyncio.run(list_organizations_api())
    ids = [o["id"] for o in payload["organizations"]]
    assert ids == ["org-a"]


def test_build_structure_response_and_validation_scoped_to_org(isolated_env: Path) -> None:
    create_organization(display_name="Org A", org_id="org-a")
    create_organization(display_name="Org B", org_id="org-b")
    ws = load_workspace()
    scoped = build_structure_response(ws, org_id="org-a")
    assert [o["id"] for o in scoped["organizations"]] == ["org-a"]
    issues_a = validate_workspace_for_org(ws, "org-a")
    assert issues_a == []


def test_cross_org_move_and_node_project_hijack_rejected_with_403(isolated_env: Path) -> None:
    _, _, root_a = create_organization(display_name="Org A", org_id="org-a")
    _, _, root_b = create_organization(display_name="Org B", org_id="org-b")
    _, div_a = add_node(node_type=NODE_DIVISION, display_name="Div A", parent_id=root_a.id)
    _, coll_a = add_node(node_type=NODE_COLLECTION, display_name="Coll A", parent_id=div_a.id, project_id="proj-a")

    # Validator and move_node both block cross-org moves
    ws = load_workspace()
    issues = validate_move(ws, div_a.id, root_b.id)
    assert any(i.code == "WORKSPACE_CROSS_ORG_MOVE" for i in issues)
    with pytest.raises(OrgIsolationError):
        move_node(div_a.id, parent_id=root_b.id)

    client = TestClient(app)
    r_move = client.post(
        f"/api/workspace/structure/nodes/{div_a.id}/move",
        json={"parent_id": root_b.id},
        headers=admin_headers(),
    )
    assert r_move.status_code == 403

    r_hijack = client.post(
        "/api/workspace/structure/nodes",
        json={
            "type": NODE_COLLECTION,
            "display_name": "Stolen",
            "parent_id": root_b.id,
            "project_id": coll_a.project_id,
        },
        headers=admin_headers(),
    )
    assert r_hijack.status_code == 403


def test_explorer_and_generate_stream_reject_cross_org_with_403(isolated_env: Path) -> None:
    _, _, root_a = create_organization(display_name="Org A", org_id="org-a")
    _, _, root_b = create_organization(display_name="Org B", org_id="org-b")
    add_node(node_type=NODE_COLLECTION, display_name="Coll B", parent_id=root_b.id, project_id="proj-b")
    client = TestClient(app)

    r_exp = client.get(
        "/api/workspace/explorer",
        params={"scope_node_id": root_b.id, "org_id": "org-a"},
        headers=org_headers("org-a"),
    )
    assert r_exp.status_code == 403

    r_filter = client.get(
        "/api/workspace/explorer",
        params={"scope_node_id": root_a.id, "org_id": "org-a", "filter_project_id": "proj-b"},
        headers=org_headers("org-a"),
    )
    assert r_filter.status_code == 403

    r_facets = client.get(
        "/api/workspace/explorer/facets",
        params={"scope_node_id": root_b.id, "org_id": "org-a"},
        headers=org_headers("org-a"),
    )
    assert r_facets.status_code == 403

    r_stream = client.post(
        "/api/workspace/generate/stream",
        json={"question": "secret?", "scope_node_id": root_b.id},
        params={"org_id": "org-a"},
        headers=org_headers("org-a"),
    )
    assert r_stream.status_code == 403


def test_delete_scope_document_direct_enforces_org_isolation(isolated_env: Path) -> None:
    from local_rag.workspace.explorer import delete_scope_document

    create_organization(display_name="Org A", org_id="org-a")
    _, _, root_b = create_organization(display_name="Org B", org_id="org-b")
    add_node(node_type=NODE_COLLECTION, display_name="Coll B", parent_id=root_b.id, project_id="proj-b")
    with pytest.raises(OrgIsolationError):
        delete_scope_document(org_id="org-a", project_id="proj-b", source="doc.pdf")


def test_org_stats_includes_quota_and_headroom_works_across_backends(
    isolated_env: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.ingest.org_quota import assert_org_chunk_quota_headroom

    create_organization(display_name="Org A", org_id="org-a")
    monkeypatch.setenv("INGEST_ORG_CHUNK_QUOTA", "100")
    with patch("api.routes.organizations.org_chunk_stats", return_value={"chunk_count": 40, "collection_count": 2}, autospec=True):
        resp = TestClient(app).get("/api/organizations/org-a/stats", headers=org_headers("org-a"))
    assert resp.status_code == 200
    body = resp.json()
    assert body["chunk_count"] == 40
    assert body["collection_count"] == 2
    assert body["chunk_quota"] == 100
    assert body["quota_utilization_pct"] == 40.0

    with patch("local_rag.org.chunk_stats.org_chunk_stats", return_value={"chunk_count": 95, "collection_count": 2}, autospec=True):
        with pytest.raises(RuntimeError, match="quota exceeded"):
            assert_org_chunk_quota_headroom(org_id="org-a", additional_chunks=10)


def test_retag_project_ids_supports_qdrant_backend(isolated_env: Path) -> None:
    from local_rag.org.metadata_ops import retag_project_ids

    _, _, root_a = create_organization(display_name="Org A", org_id="org-a")
    add_node(node_type=NODE_COLLECTION, display_name="Coll Q", parent_id=root_a.id, project_id="proj-q")
    fake_store = MagicMock()
    fake_store.iter_all_chunks.return_value = [
        (["c1", "c2"], ["doc1", "doc2"], [{"source": "a.pdf"}, {"source": "b.pdf"}])
    ]
    fake_store.update_metadatas_batch.return_value = 2
    with (
        patch("local_rag.org.metadata_ops.resolve_project_index", return_value=("qdrant", "proj_q_kb", {}), autospec=True),
        patch("local_rag.org.metadata_ops.open_dense_store_for_project", return_value=fake_store, autospec=True),
    ):
        result = retag_project_ids(["proj-q"])
    assert result["chunks_updated"] == 2
    fake_store.update_metadatas_batch.assert_called_once()
