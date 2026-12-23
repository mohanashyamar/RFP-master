"""Logging L5: log management API routes."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_ROOT / "src"))


def _client(*, admin: bool = True) -> TestClient:
    from api.deps.admin import require_platform_admin
    from api.routes import logs

    app = FastAPI()
    app.include_router(logs.router)
    if admin:
        app.dependency_overrides[require_platform_admin] = lambda: None
    return TestClient(app)


def test_log_status_returns_buffer_stats(tmp_path, monkeypatch) -> None:
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    app_log = log_dir / "app.log"
    app_log.write_text("line1\nline2\n", encoding="utf-8")
    audit_log = log_dir / "retrieval_audit.jsonl"
    audit_log.write_text("{}\n", encoding="utf-8")

    monkeypatch.setattr("local_rag.logger.LOG_FILE", app_log)
    monkeypatch.setattr("api.routes.logs.LOG_FILE", app_log)
    monkeypatch.setattr(
        "api.routes.logs._audit_path",
        lambda: audit_log,
    )
    monkeypatch.setattr(
        "api.routes.logs.get_logging_stream_stats",
        lambda: {"buffer_count": 3, "subscribers": 1},
    )

    response = _client().get("/api/logs/status")
    assert response.status_code == 200
    body = response.json()
    assert body["buffer_count"] == 3
    assert body["subscribers"] == 1
    assert body["files"]["app"]["size_bytes"] == app_log.stat().st_size
    assert body["files"]["audit"]["size_bytes"] == audit_log.stat().st_size


def test_log_tail_returns_last_lines(tmp_path, monkeypatch) -> None:
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    app_log = log_dir / "app.log"
    app_log.write_text("a\nb\nc\nd\ne\n", encoding="utf-8")
    monkeypatch.setattr("local_rag.logger.LOG_FILE", app_log)
    monkeypatch.setattr("api.routes.logs.LOG_FILE", app_log)

    response = _client().get("/api/logs/tail?lines=2")
    assert response.status_code == 200
    body = response.json()
    assert body["lines"] == ["d", "e"]
    assert body["total"] == 5


def test_log_routes_require_platform_admin() -> None:
    client = _client(admin=False)
    assert client.get("/api/logs/status").status_code == 403
    assert client.get("/api/logs/tail").status_code == 403
    assert client.get("/api/logs/stream").status_code == 403


def test_log_rotate_endpoint(monkeypatch) -> None:
    monkeypatch.setattr("api.routes.logs.rotate_app_log_file", lambda: True)
    monkeypatch.setattr("api.routes.logs.rotate_retrieval_audit_log", lambda max_bytes=0: True)
    with patch("api.routes.logs.log") as mock_log:
        response = _client().post("/api/logs/rotate")
    assert response.status_code == 200
    assert response.json() == {"app_log_rotated": True, "audit_log_rotated": True}
    mock_log.info.assert_called_once()
