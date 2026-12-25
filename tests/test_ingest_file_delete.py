"""Per-project ingest file delete (staged uploads before index)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.services.ingest_file_delete import _find_staged_file
from tests.http_auth import install_api_keys, org_headers


def test_find_staged_file_nested_upload(tmp_path: Path) -> None:
    nested = tmp_path / "incoming" / "doc.pdf"
    nested.parent.mkdir(parents=True)
    nested.write_bytes(b"x")
    found = _find_staged_file(tmp_path, "doc.pdf")
    assert found == nested


def test_delete_staged_file_via_ingest_route(
    isolated_projects: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_api_keys(monkeypatch, "org-a")
    from local_rag.project.loader import save_manifest
    from local_rag.project.manifest import new_project_manifest
    from local_rag.workspace.loader import workspace_path, save_workspace
    from local_rag.workspace.org import create_organization
    from local_rag.workspace.schema import WorkspaceManifest

    ws_file = isolated_projects.parent / "_workspace" / "workspace.yaml"
    ws_file.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(
        "local_rag.workspace.loader.workspace_path",
        lambda: ws_file,
    )
    monkeypatch.setattr(
        "local_rag.workspace.loader.workspace_root",
        lambda: ws_file.parent,
    )
    save_workspace(
        WorkspaceManifest(schema_version=3, organizations=[], nodes=[], structure_schema={}),
    )
    from local_rag.workspace.operations import add_node
    from local_rag.workspace.schema import NODE_COLLECTION

    _, _, root = create_organization(display_name="Org", org_id="org-a")
    manifest = new_project_manifest("lib-1", org_id="org-a")
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Lib",
        parent_id=root.id,
        project_id="lib-1",
    )
    save_manifest(manifest)
    uploads = isolated_projects / "lib-1" / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    (uploads / "pending.pdf").write_bytes(b"pdf")

    client = TestClient(app)
    response = client.delete(
        "/api/projects/lib-1/ingest/files/pending.pdf",
        headers=org_headers("org-a"),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["from"] == "staging"
    assert not (uploads / "pending.pdf").exists()
