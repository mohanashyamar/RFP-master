"""API wiring for deferred framework tracker items (routes delegate to kernel)."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.ingest_runtime import new_job_state
from local_rag.retrieval.errors import EmptyKBError


def _app_with_router(router, overrides: dict | None = None) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    if overrides:
        app.dependency_overrides.update(overrides)
    return TestClient(app)


def test_search_without_org_header_returns_410() -> None:
    from api.routes import search

    client = _app_with_router(search.router)
    response = client.post("/api/search", json={"query": "test query"})
    assert response.status_code == 410


def test_projects_apply_blocking_detail_is_json_string() -> None:
    from api.routes import projects
    from local_rag.compatibility import CompatibilityIssue
    from local_rag.project import ProjectManifest

    from api.deps.org_scope import require_project_member_in_org

    client = _app_with_router(
        projects.router,
        {require_project_member_in_org: lambda: "demo"},
    )
    manifest = ProjectManifest(
        project_id="demo",
        display_name="Demo",
    )
    blocking = CompatibilityIssue(
        code="dim_mismatch",
        severity="block",
        message="Embedding dimension mismatch",
        remediation="Re-ingest with the selected embedding model.",
    )
    with (
        patch("api.routes.projects.load_manifest", return_value=manifest, autospec=True),
        patch("api.routes.projects.apply_project", return_value=[blocking], autospec=True),
        patch("api.routes.projects.resolve_user_status", return_value="blocked", autospec=True),
    ):
        response = client.post("/api/projects/demo/apply")
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert isinstance(detail, str)
    parsed = json.loads(detail)
    assert parsed["status"] == "blocked"
    assert parsed["issues"][0]["code"] == "dim_mismatch"


def test_builder_apply_blocking_detail_is_json_string() -> None:
    from api.routes import builder
    from local_rag.compatibility import CompatibilityIssue
    from local_rag.project import ProjectManifest

    from api.deps.org_scope import require_project_admin_in_org

    client = _app_with_router(
        builder.router,
        {require_project_admin_in_org: lambda: "demo"},
    )
    manifest = ProjectManifest(
        project_id="demo",
        display_name="Demo",
    )
    blocking = CompatibilityIssue(
        code="dim_mismatch",
        severity="block",
        message="Embedding dimension mismatch",
        remediation="Re-ingest with the selected embedding model.",
    )
    with (
        patch("api.routes.builder.load_manifest", return_value=manifest, autospec=True),
        patch("api.routes.builder.apply_project", return_value=[blocking], autospec=True),
        patch("api.routes.builder.resolve_user_status", return_value="blocked", autospec=True),
    ):
        response = client.post("/api/builder/libraries/demo/apply")
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert isinstance(detail, str)
    parsed = json.loads(detail)
    assert parsed["status"] == "blocked"
    assert parsed["issues"][0]["code"] == "dim_mismatch"


def test_ingest_job_state_includes_progress() -> None:
    job = new_job_state()
    assert "progress" in job
    assert job["progress"] is None


def test_projects_archived_route() -> None:
    from api.routes import projects
    from local_rag.security.api_key_registry import bind_request_api_key_scope

    client = _app_with_router(projects.router)
    bind_request_api_key_scope(frozenset({"*"}))
    try:
        with patch(
            "api.routes.projects.list_archived_projects",
            return_value=[{"project_id": "old-lib", "archived_at": "2026-01-01"}],
            autospec=True,
        ):
            response = client.get("/api/projects/archived")
    finally:
        bind_request_api_key_scope(None)
    assert response.status_code == 200
    assert response.json()["archived"][0]["project_id"] == "old-lib"


def test_builder_delete_credential_route() -> None:
    from api.routes import builder

    from api.deps.admin import require_platform_admin

    client = _app_with_router(builder.router, {require_platform_admin: lambda: None})
    with patch("api.routes.builder.delete_credential", return_value=True, autospec=True):
        response = client.delete("/api/builder/credentials/my-key")
    assert response.status_code == 200
    with patch("api.routes.builder.delete_credential", return_value=False, autospec=True):
        response = client.delete("/api/builder/credentials/missing")
    assert response.status_code == 404


def test_logs_audit_route_empty_when_no_file() -> None:
    from api.routes import logs

    from api.deps.admin import require_platform_admin

    client = _app_with_router(logs.router, {require_platform_admin: lambda: None})
    with patch("api.routes.logs._audit_path", autospec=True) as mock_path:
        mock_path.return_value.is_file.return_value = False
        response = client.get("/api/logs/audit?limit=5")
    assert response.status_code == 200
    body = response.json()
    assert "entries" in body


def test_projects_metadata_values_delegates_to_kernel() -> None:
    from api.routes import projects
    from local_rag.project import ProjectManifest

    from api.deps.org_scope import require_project_reader_in_org

    client = _app_with_router(
        projects.router,
        {require_project_reader_in_org: lambda: "demo"},
    )
    manifest = ProjectManifest(
        project_id="demo",
        display_name="Demo",
    )
    with (
        patch("api.routes.projects.load_manifest", return_value=manifest, autospec=True),
        patch("local_rag.project.loader.apply_project", autospec=True),
        patch(
            "local_rag.index.operations.list_metadata_values",
            return_value=["2024", "2025"],
            autospec=True,
        ) as mock_list,
    ):
        response = client.get("/api/projects/demo/metadata-values?field=doc_year")
    assert response.status_code == 200
    assert response.json()["values"] == ["2024", "2025"]
    mock_list.assert_called_once_with("doc_year")


def test_generate_stream_emits_token_and_done_events() -> None:
    from api.routes import generate

    client = _app_with_router(generate.router)

    class FakeSearch:
        status = "ok"

    class FakeCtx:
        search_outcome = FakeSearch()

    async def fake_stream(*_args, **_kwargs):
        yield "Hello"
        yield " world"

    with (
        patch("api.routes.generate.prepare_org_generate", return_value=FakeCtx(), autospec=True),
        patch("api.routes.generate.stream_org_generate_tokens", new=fake_stream),
        patch("api.routes.generate.finalize_scoped_answer", return_value="Hello world", autospec=True),
        patch(
            "api.routes.generate.org_generate_payload",
            return_value={"answer": "Hello world", "status": "ok"},
            autospec=True,
        ),
        patch("api.routes.generate.org_scoped_execution", autospec=True) as mock_scope,
        patch("api.deps.org_request.assert_caller_may_access_org", autospec=True),
        patch("api.deps.org_request.require_org_reader", autospec=True),
        patch("api.deps.org_request.require_org_structure_complete", autospec=True),
        patch("api.routes.generate._where_from_request", return_value=None, autospec=True),
    ):
        mock_scope.return_value.__enter__.return_value = MagicMock(
            org_id="default",
            project_ids=[],
            scope_node_id="root",
        )
        response = client.post(
            "/api/generate/stream",
            json={"question": "What is RAG?"},
            headers={"X-Org-Id": "default"},
        )

    assert response.status_code == 200
    events = []
    for line in response.text.splitlines():
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))
    types = [event["type"] for event in events]
    assert "token" in types
    assert types[-1] == "done"
    token_text = "".join(event.get("text", "") for event in events if event["type"] == "token")
    assert token_text == "Hello world"
