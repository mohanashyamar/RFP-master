"""Organizations table migration and admin soft-delete."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from local_rag.adapters.fastapi.factory import create_api_app
from api.routes import admin_organizations

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[1] / "alembic" / "versions" / "007_organizations_table.py"
)


def test_007_migration_revision_chain() -> None:
    text = _MIGRATION_PATH.read_text(encoding="utf-8")
    assert 'revision: str = "007"' in text
    assert 'down_revision: str | None = "006"' in text


def test_sync_api_key_orgs_writes_join_rows() -> None:
    from local_rag.db.organization_store import sync_api_key_orgs

    conn = MagicMock()
    sync_api_key_orgs(conn, 42, ["org-a", "org-b"])
    sql_batch = " ".join(str(call.args[0]) for call in conn.execute.call_args_list)
    assert "api_key_orgs" in sql_batch
    assert "organizations" not in sql_batch


def test_sync_api_key_orgs_skips_wildcard() -> None:
    from local_rag.db.organization_store import sync_api_key_orgs

    conn = MagicMock()
    sync_api_key_orgs(conn, 1, "*", wildcard=True)
    conn.execute.assert_called_once()
    assert "DELETE FROM api_key_orgs" in str(conn.execute.call_args.args[0])


def test_is_org_active_defaults_true_when_row_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/db")
    with patch("local_rag.db.organization_store.get_organization", return_value=None):
        from local_rag.db.organization_store import is_org_active

        assert is_org_active("unknown-org") is True


def _admin_test_app():
    return create_api_app(
        title="t",
        description="t",
        version="0",
        routers=[admin_organizations.router],
    )


def _stub_postgres_keys(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    def _keys_from_env():
        from local_rag.security.api_key_registry import _parse_scoped_keys

        return _parse_scoped_keys(raw) if raw else ({}, {})

    monkeypatch.setattr(
        "local_rag.security.postgres_api_keys.load_postgres_api_key_registries",
        _keys_from_env,
    )
    monkeypatch.setattr(
        "local_rag.security.postgres_api_keys.touch_api_key_last_used",
        lambda _key_hash: None,
    )
    from local_rag.security.api_key_cache import invalidate_api_key_cache

    invalidate_api_key_cache()


def test_admin_soft_delete_requires_platform_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/db")
    _stub_postgres_keys(monkeypatch, "")
    client = TestClient(_admin_test_app())
    response = client.delete("/api/admin/organizations/test-org")
    assert response.status_code == 401


def test_admin_soft_delete_rejects_org_scoped_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/db")
    monkeypatch.setenv("SMARTD_API_KEYS", '{"tenant-key": ["test-org"]}')
    _stub_postgres_keys(monkeypatch, '{"tenant-key": ["test-org"]}')
    client = TestClient(_admin_test_app())
    response = client.delete(
        "/api/admin/organizations/test-org",
        headers={"X-API-Key": "tenant-key"},
    )
    assert response.status_code == 403


def test_admin_soft_delete_invokes_service(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@localhost/db")
    monkeypatch.setenv("SMARTD_API_KEYS", '{"admin-key": ["*"]}')
    _stub_postgres_keys(monkeypatch, '{"admin-key": ["*"]}')
    monkeypatch.setattr(
        "api.deps.admin.get_request_api_key_scope",
        lambda: frozenset({"*"}),
    )
    with patch(
        "api.services.org_deletion.admin_soft_delete_organization",
        return_value={"org_id": "test-org", "status": "inactive", "revoked_keys": 2},
    ) as mock_delete:
        client = TestClient(_admin_test_app())
        response = client.delete(
            "/api/admin/organizations/test-org",
            headers={"X-API-Key": "admin-key"},
        )
    assert response.status_code == 200
    assert response.json()["revoked_keys"] == 2
    mock_delete.assert_called_once_with("test-org")


def test_user_org_grant_fk_documented_in_migration_sql() -> None:
    text = _MIGRATION_PATH.read_text(encoding="utf-8")
    assert "fk_user_org_grants_org_id" in text
    assert "REFERENCES organizations(org_id)" in text
