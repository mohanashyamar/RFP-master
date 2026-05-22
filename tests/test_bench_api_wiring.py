"""Bench API route wiring smoke tests (TestClient, no live models required for health)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))


@pytest.fixture(scope="module")
def client() -> TestClient:
    from api.main import app
    return TestClient(app)


def test_bench_health_reports_playground_surface(client: TestClient) -> None:
    r = client.get("/api/bench/health")
    assert r.status_code == 200
    body = r.json()
    assert body.get("surface") == "bench_playground"
    assert "db_path" in body
    assert "vector_db/_bench" in body["db_path"].replace("\\", "/")


def test_bench_status_surface(client: TestClient) -> None:
    r = client.get("/api/bench/status")
    assert r.status_code == 200
    assert r.json().get("surface") == "bench_playground"


def test_bench_ingest_files_empty(client: TestClient) -> None:
    r = client.get("/api/bench/ingest/files")
    assert r.status_code == 200
    assert "files" in r.json()


def test_bench_ingest_job_idle(client: TestClient) -> None:
    r = client.get("/api/bench/ingest/job")
    assert r.status_code == 200
    assert r.json().get("status") in {"idle", "running", "done", "error"}


def test_bench_probe_model(client: TestClient) -> None:
    r = client.post(
        "/api/bench/models/probe",
        json={"model_id": "BAAI/bge-small-en-v1.5", "load_weights": False},
    )
    assert r.status_code == 200
    body = r.json()
    assert body.get("dimensions") == 384


def test_bench_validate_combo(client: TestClient) -> None:
    r = client.post(
        "/api/bench/models/validate-combo",
        json={
            "embedding_model": "BAAI/bge-small-en-v1.5",
            "reranker_model": "BAAI/bge-reranker-base",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert "embedding_dimensions" in body
    assert "labels" in body


def test_bench_search_empty_when_no_chunks(client: TestClient) -> None:
    r = client.post(
        "/api/bench/search",
        json={"query": "test query", "max_results": 3},
    )
    if r.status_code == 503:
        pytest.skip("Vectorstore not loaded in test env (models not bootstrapped)")
    assert r.status_code == 200
    assert r.json().get("total_found", 0) >= 0


def test_bench_upload_legacy_path(client: TestClient) -> None:
    """Early bench UI called POST /api/bench/upload (no /ingest prefix)."""
    r = client.post(
        "/api/bench/upload",
        files=[("files", ("legacy.txt", b"legacy path", "text/plain"))],
    )
    assert r.status_code == 200
    assert r.json().get("staged_count", 0) >= 1


def test_bench_upload_stages_txt(client: TestClient) -> None:
    r = client.post(
        "/api/bench/ingest/upload",
        files=[("files", ("sample.txt", b"hello bench", "text/plain"))],
    )
    assert r.status_code == 200
    body = r.json()
    assert body.get("staged_count", 0) >= 1
    assert body.get("flow") == "bench_playground"


def test_bench_upload_rejects_unsupported_only(client: TestClient) -> None:
    r = client.post(
        "/api/bench/ingest/upload",
        files=[("files", ("notes.bin", b"orphan", "application/octet-stream"))],
    )
    assert r.status_code == 400
    assert "accepted" in r.json().get("detail", "").lower()


def test_bench_upload_rejects_unsupported_ext(client: TestClient) -> None:
    r = client.post(
        "/api/bench/ingest/upload",
        files=[("files", ("bad.exe", b"x", "application/octet-stream"))],
    )
    assert r.status_code == 400


def test_bench_log_handler_attached_on_health(client: TestClient) -> None:
    from local_rag.logging_config import _BENCH_HANDLER

    client.get("/api/bench/health")
    assert _BENCH_HANDLER is not None


def test_product_ingest_requires_active_project(client: TestClient) -> None:
    """Bench must not satisfy product ingest without active project."""
    from local_rag.project.context import set_active_project_id

    set_active_project_id(None)
    r = client.post("/api/ingest/start", json={"clean_first": False})
    assert r.status_code == 400
    assert "active library" in r.json().get("detail", "").lower()
