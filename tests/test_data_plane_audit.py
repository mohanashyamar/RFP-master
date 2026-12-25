"""Data-plane audit log (P3-03)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from local_rag.db.audit import (
    AuditEntry,
    audit_log,
    platform_org_id,
    query_text_hash,
    _write_entry,
)

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "010_data_plane_audit_log.py"
)


def test_010_migration_revision_chain() -> None:
    text = _MIGRATION_PATH.read_text(encoding="utf-8")
    assert 'revision: str = "010"' in text
    assert 'down_revision: str | None = "009"' in text
    assert "data_audit_log" in text
    assert "api_key_id BIGINT" in text


def test_schema_sql_includes_data_audit_log() -> None:
    from local_rag.db import schema_sql

    ddl = "\n".join(schema_sql.ALL_DDL_STATEMENTS)
    assert "data_audit_log" in ddl
    assert "data_audit_log_org_time_idx" in ddl


def test_query_text_hash_is_sha256_hex() -> None:
    digest = query_text_hash("What is our SLA?")
    assert len(digest) == 64
    assert digest == query_text_hash("What is our SLA?")
    assert digest != query_text_hash("other query")


def test_audit_log_skips_without_org_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("local_rag.db.audit.get_active_org_id", lambda: None)
    with patch("local_rag.db.audit._ensure_worker", autospec=True) as mock_worker:
        audit_log(action="search", resource_id="abc")
        mock_worker.assert_not_called()


def test_audit_log_enqueues_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("local_rag.db.audit.get_active_org_id", lambda: "org-a")
    monkeypatch.setattr("local_rag.db.audit.principal_id", lambda: "user-1")
    captured: list[AuditEntry] = []

    with patch("local_rag.db.audit._ensure_worker", autospec=True), patch("local_rag.db.audit._audit_queue") as mock_q:
        mock_q.put.side_effect = lambda e: captured.append(e)
        q_hash = query_text_hash("find contracts")
        audit_log(
            action="search",
            resource_type="query",
            resource_id=q_hash,
            metadata={"query_hash": q_hash},
        )
    assert len(captured) == 1
    entry = captured[0]
    assert entry.org_id == "org-a"
    assert entry.action == "search"
    assert entry.user_id == "user-1"
    assert entry.resource_id == q_hash
    assert entry.metadata == {"query_hash": q_hash}


def test_write_entry_uses_bypass_rls_and_no_raw_query() -> None:
    conn = MagicMock()
    cursor = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cursor
    q_hash = query_text_hash("secret question text")
    entry = AuditEntry(
        org_id="org-a",
        action="search",
        user_id="11111111-1111-1111-1111-111111111111",
        resource_type="query",
        resource_id=q_hash,
        metadata={"query_hash": q_hash, "max_results": 5},
    )
    with patch("local_rag.db.postgres.is_postgres_store_enabled", return_value=True, autospec=True), patch(
        "local_rag.db.postgres.get_postgres_connection"
    , autospec=True) as mock_conn:
        mock_conn.return_value.__enter__.return_value = conn
        _write_entry(entry)
    sql, params = cursor.execute.call_args.args
    assert "INSERT INTO data_audit_log" in sql
    assert "secret question text" not in json.dumps(params)
    assert q_hash in params
    mock_conn.assert_called_once_with(bypass_rls=True)
    conn.commit.assert_called_once()


def test_admin_audit_requires_platform_admin() -> None:
    from api.deps.admin import require_platform_admin

    with patch("api.deps.admin.get_request_api_key_scope", return_value=frozenset({"org-a"}), autospec=True):
        with pytest.raises(HTTPException) as exc:
            require_platform_admin()
        assert exc.value.status_code == 403


def test_admin_audit_returns_events() -> None:
    from api.routes.admin_audit import list_data_audit_log

    sample = [
        {
            "id": 1,
            "event_time": "2026-06-09T12:00:00+00:00",
            "org_id": "org-a",
            "user_id": "u1",
            "api_key_id": None,
            "actor_ip": "127.0.0.1",
            "action": "search",
            "resource_type": "query",
            "resource_id": query_text_hash("hello"),
            "metadata": {"query_hash": query_text_hash("hello")},
        }
    ]
    with patch("api.routes.admin_audit.is_postgres_store_enabled", return_value=True, autospec=True), patch(
        "api.routes.admin_audit.query_data_audit_log",
        return_value=sample,
        autospec=True,
    ):
        result = list_data_audit_log(
            _=None,
            org_id="org-a",
            user_id=None,
            action="search",
            from_time=None,
            to_time=None,
            limit=50,
        )
    assert result["count"] == 1
    assert result["events"][0]["action"] == "search"


def test_platform_org_id_constant() -> None:
    assert platform_org_id() == "platform"
