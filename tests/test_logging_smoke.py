"""LOGGING_PLAN §12 smoke — full app wiring via TestClient (no separate uvicorn session)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))


@pytest.fixture(scope="module")
def client() -> TestClient:
    from api.main import app

    return TestClient(app)


def test_smoke_health_ok(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert "status" in body


def test_smoke_logs_status_tail_rotate(client: TestClient) -> None:
    status = client.get("/api/logs/status")
    assert status.status_code in {401, 403}

    tail = client.get("/api/logs/tail?lines=50")
    assert tail.status_code in {401, 403}

    rotate = client.post("/api/logs/rotate")
    assert rotate.status_code in {401, 403}


def test_smoke_middleware_stamps_request_id_on_api_call(client: TestClient) -> None:
    from local_rag.logger import log_buffer

    before = len(log_buffer)
    response = client.get("/api/logs/status")
    assert response.status_code in {401, 403}
    new_entries = list(log_buffer)[before:]
    assert new_entries, "expected in-memory log entries after /api/logs/status"
    with_req = [entry for entry in new_entries if entry.get("request_id")]
    assert with_req, "SSE buffer entries should include request_id from middleware"
    summary = [entry for entry in new_entries if "→" in str(entry.get("message", ""))]
    assert summary, "middleware should log HTTP summary line for non-skipped paths"


def test_smoke_health_path_skips_middleware_summary(client: TestClient) -> None:
    from local_rag.logger import log_buffer

    before = len(log_buffer)
    response = client.get("/api/health/live")
    assert response.status_code == 200
    new_entries = list(log_buffer)[before:]
    summaries = [entry for entry in new_entries if "→" in str(entry.get("message", ""))]
    assert not summaries, "/api/health/live should not emit middleware summary lines"
