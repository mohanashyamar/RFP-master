"""list_projects skips invalid on-disk directory names."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.project.loader import MANIFEST_FILENAME, list_projects


@pytest.fixture
def projects_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / "projects"
    root.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: root)
    return root


def test_list_projects_skips_invalid_project_id_dir(projects_root: Path) -> None:
    valid = projects_root / "my-lib"
    valid.mkdir()
    (valid / MANIFEST_FILENAME).write_text(
        "schema_version: 1\nproject_id: my-lib\ndisplay_name: My Lib\n",
        encoding="utf-8",
    )
    invalid = projects_root / "proposals.archived"
    invalid.mkdir()
    (invalid / MANIFEST_FILENAME).write_text(
        "schema_version: 1\nproject_id: proposals.archived\ndisplay_name: Archived\n",
        encoding="utf-8",
    )
    assert list_projects() == ["my-lib"]


def test_get_projects_ignores_invalid_dirs(projects_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from api.main import app
    from local_rag.project.loader import save_manifest
    from local_rag.project.manifest import new_project_manifest

    valid = projects_root / "demo"
    valid.mkdir()
    save_manifest(new_project_manifest("demo"))
    invalid = projects_root / "test.archived"
    invalid.mkdir()
    (invalid / MANIFEST_FILENAME).write_text("schema_version: 1\n", encoding="utf-8")

    ws = projects_root / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", projects_root.parent)

    from tests.http_auth import admin_headers, install_api_keys

    install_api_keys(monkeypatch, "org-a")
    client = TestClient(app)
    r = client.get("/api/projects", headers=admin_headers())
    assert r.status_code == 200
    ids = {p["project_id"] for p in r.json()["projects"]}
    assert "demo" in ids
    assert "test.archived" not in ids


def test_get_projects_scopes_to_org_header(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from api.main import app

    captured: dict[str, str] = {}

    def _allow(org_id: str) -> str:
        captured["org_id"] = org_id
        return org_id

    monkeypatch.setattr("api.deps.api_key_scope.assert_caller_may_access_org", _allow)
    monkeypatch.setattr("local_rag.workspace.org.project_ids_for_org", lambda _org_id: [])
    monkeypatch.setattr("local_rag.project.loader.list_projects", lambda: [])

    client = TestClient(app)
    response = client.get("/api/projects", headers={"X-Org-Id": "rag-studio-demo"})
    assert response.status_code == 200
    assert captured["org_id"] == "rag-studio-demo"
    assert response.json()["org_id"] == "rag-studio-demo"
