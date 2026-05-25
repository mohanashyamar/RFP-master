"""API wiring for deferred framework tracker items (routes delegate to kernel)."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.ingest_runtime import new_job_state
from local_rag.retrieval.errors import EmptyKBError


def _app_with_router(router) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_search_empty_kb_returns_503() -> None:
    from api.routes import search

    client = _app_with_router(search.router)
    ready_status = MagicMock(chunk_count=0, message="")
    with (
        patch("api.routes.search.vectorstore.is_ready", return_value=True),
        patch("api.routes.search.vectorstore.status", return_value=ready_status),
        patch(
            "api.routes.search.execute_retrieval_strict",
            side_effect=EmptyKBError("empty"),
        ),
    ):
        response = client.post("/api/search", json={"query": "test query"})
    assert response.status_code == 503


def test_projects_apply_blocking_detail_is_json_string() -> None:
    from api.routes import projects
    from local_rag.compatibility import CompatibilityIssue
    from local_rag.project import ProjectManifest

    client = _app_with_router(projects.router)
    manifest = ProjectManifest(
        project_id="demo",
        display_name="Demo",
        search_stack="balanced",
    )
    blocking = CompatibilityIssue(
        code="dim_mismatch",
        severity="block",
        message="Embedding dimension mismatch",
        remediation="Re-ingest with the selected embedding model.",
    )
    with (
        patch("api.routes.projects.load_manifest", return_value=manifest),
        patch("api.routes.projects.apply_project", return_value=[blocking]),
        patch("api.routes.projects.resolve_user_status", return_value="blocked"),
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

    client = _app_with_router(builder.router)
    manifest = ProjectManifest(
        project_id="demo",
        display_name="Demo",
        search_stack="balanced",
    )
    blocking = CompatibilityIssue(
        code="dim_mismatch",
        severity="block",
        message="Embedding dimension mismatch",
        remediation="Re-ingest with the selected embedding model.",
    )
    with (
        patch("api.routes.builder.load_manifest", return_value=manifest),
        patch("api.routes.builder.apply_project", return_value=[blocking]),
        patch("api.routes.builder.resolve_user_status", return_value="blocked"),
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

    client = _app_with_router(projects.router)
    with patch(
        "api.routes.projects.list_archived_projects",
        return_value=[{"project_id": "old-lib", "archived_at": "2026-01-01"}],
    ):
        response = client.get("/api/projects/archived")
    assert response.status_code == 200
    assert response.json()["archived"][0]["project_id"] == "old-lib"


def test_builder_delete_credential_route() -> None:
    from api.routes import builder

    client = _app_with_router(builder.router)
    with patch("api.routes.builder.delete_credential", return_value=True):
        response = client.delete("/api/builder/credentials/my-key")
    assert response.status_code == 200
    with patch("api.routes.builder.delete_credential", return_value=False):
        response = client.delete("/api/builder/credentials/missing")
    assert response.status_code == 404


def test_logs_audit_route_empty_when_no_file() -> None:
    from api.routes import logs

    client = _app_with_router(logs.router)
    with patch("api.routes.logs._audit_path") as mock_path:
        mock_path.return_value.is_file.return_value = False
        response = client.get("/api/logs/audit?limit=5")
    assert response.status_code == 200
    body = response.json()
    assert "entries" in body


def test_projects_metadata_values_delegates_to_kernel() -> None:
    from api.routes import projects
    from local_rag.project import ProjectManifest

    client = _app_with_router(projects.router)
    manifest = ProjectManifest(
        project_id="demo",
        display_name="Demo",
        search_stack="balanced",
    )
    with (
        patch("api.routes.projects.load_manifest", return_value=manifest),
        patch("api.routes.projects.apply_project"),
        patch(
            "local_rag.index.operations.list_metadata_values",
            return_value=["2024", "2025"],
        ) as mock_list,
    ):
        response = client.get("/api/projects/demo/metadata-values?field=doc_year")
    assert response.status_code == 200
    assert response.json()["values"] == ["2024", "2025"]
    mock_list.assert_called_once_with("doc_year")


def test_generate_stream_emits_token_and_done_events() -> None:
    from api.routes import generate

    client = _app_with_router(generate.router)

    class FakeOutcome:
        status = "ok"
        results = []
        message = ""
        metadata = MagicMock(
            variant_count=1,
            variant_failures=0,
            candidate_count=0,
            rerank_count=0,
            source_count=0,
            retrieval_ms=1.0,
            rerank_ms=0.0,
            total_ms=1.0,
            top_score=0.9,
            used_rescue=False,
        )
        traces = None

    async def fake_stream(*_args, **_kwargs):
        yield "Hello"
        yield " world"

    gen_cfg = MagicMock(
        enabled=True,
        user_template="{question}\n{context}",
        effective_system_prompt=lambda: "system",
        max_output_tokens=100,
        temperature=0.0,
    )
    pipeline = MagicMock()
    pipeline.compile_context.return_value = "ctx"

    with (
        patch("api.routes.generate.vectorstore.is_ready", return_value=True),
        patch("api.routes.generate.config.get_active_manifest", return_value=None),
        patch("api.routes.generate.execute_retrieval_strict", return_value=FakeOutcome()),
        patch("api.routes.generate.GenerationPipeline", return_value=pipeline),
        patch("api.routes.generate.generation_from_manifest", return_value=gen_cfg),
        patch("api.routes.generate.generation_llm_env"),
        patch(
            "api.routes.generate.llm.generate_stream_async",
            new=fake_stream,
        ),
        patch(
            "api.routes.generate.sanitize_generation_answer",
            side_effect=lambda text: text,
        ),
    ):
        response = client.post(
            "/api/generate/stream",
            json={"question": "What is RAG?"},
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
