"""Regression tests for Section 1 ingest auth gates.

Verified (Section 1 skeptical review):
- reload/cancel/upload/start parity via mutation gates + audit
- list/job reader dep (org-scoped ProjectOrgScope)
- success hook org propagation; wipe index binding reconcile
- insecure API profile guard; platform key startup warning (Phase B)
- atomic start, rate limit, concurrency, idempotency (Phase C)

Rejected / overstated in original analysis:
- ContextVar-only mutation gates (fixed: explicit scope.org_id)
- JWT assert_api_key_allows_org no-op for normal HTTP JWT
- project_runtime_scope global leak (uses contextvars)
"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from api.deps.org_role import require_org_member
from local_rag.project.loader import save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.runtime.security_flags import reset_runtime_security_flags_for_tests
from local_rag.security.api_key_registry import bind_request_api_key_org_roles, bind_request_api_key_scope
from local_rag.workspace.operations import add_node
from local_rag.workspace.org import create_organization
from local_rag.workspace.schema import NODE_COLLECTION


@pytest.fixture(autouse=True)
def reset_ingest_job_state() -> None:
    from api.ingest_jobs import job_store
    from api.jobs.ingest_queue import unregister_org_active_job

    for ns in ("lib-a", "product"):
        job, lock = job_store.namespace(ns)
        with lock:
            job.update(
                running=False,
                status="idle",
                logs=[],
                progress=None,
                started_at=None,
                finished_at=None,
            )
        job_store.reset_cancel_token(ns)
    unregister_org_active_job("org-a", "lib-a")


@pytest.fixture
def ingest_auth_client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.delenv("SMARTD_ALLOW_INSECURE_API", raising=False)
    monkeypatch.delenv("PROJECT_STORE", raising=False)
    monkeypatch.setenv("PROJECT_STORE", "yaml")
    monkeypatch.setenv(
        "SMARTD_API_KEYS",
        json.dumps({"member-key": ["org-a"], "other-key": ["org-a"]}),
    )
    monkeypatch.delenv("SMARTD_API_KEY", raising=False)
    reset_runtime_security_flags_for_tests()
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    save_manifest(new_project_manifest("lib-a", display_name="A"))
    _, _, root_a = create_organization(display_name="Org A", org_id="org-a")
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Coll A",
        parent_id=root_a.id,
        project_id="lib-a",
    )
    from api.main import app

    yield TestClient(app, raise_server_exceptions=False)
    reset_runtime_security_flags_for_tests()


@pytest.fixture
def ingest_readonly_client(tmp_path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.delenv("SMARTD_ALLOW_INSECURE_API", raising=False)
    monkeypatch.delenv("PROJECT_STORE", raising=False)
    monkeypatch.setenv("PROJECT_STORE", "yaml")
    monkeypatch.setenv(
        "SMARTD_API_KEYS",
        json.dumps({"reader": [{"org": "org-a", "role": "readonly"}]}),
    )
    monkeypatch.delenv("SMARTD_API_KEY", raising=False)
    reset_runtime_security_flags_for_tests()
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    save_manifest(new_project_manifest("lib-a", display_name="A"))
    _, _, root_a = create_organization(display_name="Org A", org_id="org-a")
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Coll A",
        parent_id=root_a.id,
        project_id="lib-a",
    )
    from api.main import app

    yield TestClient(app, raise_server_exceptions=False)
    reset_runtime_security_flags_for_tests()


def test_require_org_member_fails_without_auth_in_prod_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_runtime_security_flags_for_tests()
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.delenv("SMARTD_ALLOW_INSECURE_API", raising=False)
    bind_request_api_key_scope(None)
    bind_request_api_key_org_roles(None)
    with pytest.raises(HTTPException) as exc:
        require_org_member("org-a")
    assert exc.value.status_code == 403
    reset_runtime_security_flags_for_tests()


def test_dry_run_blocked_when_structure_incomplete(ingest_auth_client: TestClient) -> None:
    with patch(
        "api.deps.structure_completeness.org_structure_incomplete_message",
        return_value="structure incomplete",
        autospec=True,
    ):
        response = ingest_auth_client.post(
            "/api/projects/lib-a/ingest/dry-run",
            json={"clean_first": False},
            headers={"X-API-Key": "member-key", "X-Org-Id": "org-a"},
        )
    assert response.status_code == 400
    assert "structure incomplete" in response.json()["detail"]


def test_clean_blocked_when_structure_incomplete(ingest_auth_client: TestClient) -> None:
    with patch(
        "api.deps.structure_completeness.org_structure_incomplete_message",
        return_value="structure incomplete",
        autospec=True,
    ):
        response = ingest_auth_client.post(
            "/api/projects/lib-a/ingest/clean",
            headers={"X-API-Key": "member-key", "X-Org-Id": "org-a"},
        )
    assert response.status_code == 400
    assert "structure incomplete" in response.json()["detail"]


def test_ingest_upload_allowed_for_api_key_with_restricted_node_write(
    ingest_auth_client: TestClient,
) -> None:
    from local_rag.workspace.loader import load_workspace, save_workspace

    manifest = load_workspace()
    node = next(n for n in manifest.nodes if n.project_id == "lib-a")
    node.permissions = {"write": ["alice-only"]}
    save_workspace(manifest)
    response = ingest_auth_client.post(
        "/api/projects/lib-a/ingest/upload",
        files=[("files", ("doc.txt", b"hello", "text/plain"))],
        headers={"X-API-Key": "member-key", "X-Org-Id": "org-a"},
    )
    assert response.status_code == 200


def test_start_ingest_uses_validated_org_in_queue_payload(
    ingest_auth_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def _fake_dispatch(request) -> dict[str, str]:
        captured["org_id"] = getattr(request, "org_id", None)
        captured["queue_payload_org"] = getattr(request, "org_id", None)
        return {"status": "started", "job_id": "job-1", "queue": False}

    monkeypatch.setattr("api.services.ingest_start.dispatch_project_ingest_start", _fake_dispatch)
    monkeypatch.setattr("api.routes.project_ingest.require_embedding_ready_for_ingest", lambda _pid: None)

    response = ingest_auth_client.post(
        "/api/projects/lib-a/ingest/start",
        json={"clean_first": True, "sweep_removed_sources": False},
        headers={"X-API-Key": "member-key", "X-Org-Id": "org-a"},
    )
    assert response.status_code == 200
    assert captured.get("org_id") == "org-a"


def test_reload_blocked_when_structure_incomplete(ingest_auth_client: TestClient) -> None:
    with patch(
        "api.deps.structure_completeness.org_structure_incomplete_message",
        return_value="structure incomplete",
        autospec=True,
    ):
        response = ingest_auth_client.post(
            "/api/projects/lib-a/ingest/reload",
            headers={"X-API-Key": "member-key", "X-Org-Id": "org-a"},
        )
    assert response.status_code == 400
    assert "structure incomplete" in response.json()["detail"]


def test_cancel_blocked_when_structure_incomplete(ingest_auth_client: TestClient) -> None:
    with patch(
        "api.deps.structure_completeness.org_structure_incomplete_message",
        return_value="structure incomplete",
        autospec=True,
    ):
        response = ingest_auth_client.post(
            "/api/projects/lib-a/ingest/cancel",
            headers={"X-API-Key": "member-key", "X-Org-Id": "org-a"},
        )
    assert response.status_code == 400
    assert "structure incomplete" in response.json()["detail"]


def test_reload_allowed_for_api_key_with_restricted_node_write(
    ingest_auth_client: TestClient,
) -> None:
    from local_rag.workspace.loader import load_workspace, save_workspace

    manifest = load_workspace()
    node = next(n for n in manifest.nodes if n.project_id == "lib-a")
    node.permissions = {"write": ["alice-only"]}
    save_workspace(manifest)
    response = ingest_auth_client.post(
        "/api/projects/lib-a/ingest/reload",
        headers={"X-API-Key": "member-key", "X-Org-Id": "org-a"},
    )
    assert response.status_code == 200


def test_list_files_and_job_status_succeed_with_readonly_api_key(
    ingest_readonly_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "local_rag.index.source_catalog.project_indexed_sources",
        lambda _pid: ({}, set()),
    )
    headers = {"X-API-Key": "reader", "X-Org-Id": "org-a"}
    files_response = ingest_readonly_client.get(
        "/api/projects/lib-a/ingest/files",
        headers=headers,
    )
    assert files_response.status_code == 200
    job_response = ingest_readonly_client.get(
        "/api/projects/lib-a/ingest/job",
        headers=headers,
    )
    assert job_response.status_code == 200


def test_readonly_key_cannot_reload(
    ingest_readonly_client: TestClient,
) -> None:
    response = ingest_readonly_client.post(
        "/api/projects/lib-a/ingest/reload",
        headers={"X-API-Key": "reader", "X-Org-Id": "org-a"},
    )
    assert response.status_code == 403


def test_on_project_ingest_success_sets_org_context() -> None:
    from api.routes.project_ingest import on_project_ingest_success

    captured: dict[str, str | None] = {}

    class FakeManifest:
        project_id = "lib-a"
        index = {}

    def _fake_set_active_org_id(org_id: str | None) -> object:
        captured["org_id"] = org_id
        return object()

    hook = on_project_ingest_success("lib-a", org_id="org-a")
    with (
        patch("api.routes.project_ingest.load_manifest", return_value=FakeManifest(), autospec=True),
        patch(
            "local_rag.runtime_config.snapshot.RuntimeSnapshot.from_manifest",
            return_value=object(),
            autospec=True,
        ),
        patch("local_rag.project_scope.project_runtime_scope", autospec=True),
        patch("local_rag.index.operations.reload_store", autospec=True),
        patch("api.routes.project_ingest.finalize_ingest_for_project", autospec=True),
        patch(
            "local_rag.org.context.set_active_org_id",
            side_effect=_fake_set_active_org_id,
            autospec=True,
        ),
        patch("local_rag.org.context.reset_active_org_id", autospec=True),
    ):
        hook()
    assert captured.get("org_id") == "org-a"


def test_clean_blocked_when_manifest_tenant_stale(
    ingest_auth_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.project.loader import load_manifest
    from local_rag.runtime_config.snapshot import RuntimeSnapshot

    manifest = load_manifest("lib-a")
    assert manifest is not None
    snapshot = RuntimeSnapshot.from_manifest(manifest)
    monkeypatch.setattr(
        "api.deps.ingest_guards.resolve_vector_index_for_project",
        lambda _pid, _idx: {
            "collection": snapshot.active_collection_name(),
            "tenant": "stale-tenant-value",
            "database": snapshot.active_database(),
        },
    )
    response = ingest_auth_client.post(
        "/api/projects/lib-a/ingest/clean",
        headers={"X-API-Key": "member-key", "X-Org-Id": "org-a"},
    )
    assert response.status_code == 403
    assert "tenant" in response.json()["detail"].lower()


def test_project_folder_ingest_runner_requires_org_id() -> None:
    from api.routes.project_ingest import project_folder_ingest_runner

    with pytest.raises(ValueError, match="org_id is required"):
        project_folder_ingest_runner("lib-a", org_id="")


def test_require_project_org_scope_for_reader_returns_binding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from api.deps.org_scope import ProjectOrgScope, require_project_org_scope_for_reader

    monkeypatch.setattr(
        "api.deps.org_scope.validate_project_org_access",
        lambda project_id, org_id=None, x_org_id=None: "org-a",
    )
    monkeypatch.setattr("api.deps.org_scope.require_org_reader", lambda oid: None)
    scope = require_project_org_scope_for_reader("lib-a", org_id="org-a")
    assert scope == ProjectOrgScope(project_id="lib-a", org_id="org-a")
