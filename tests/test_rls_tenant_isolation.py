"""Postgres row-level security (P3-01)."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from local_rag.db.rls import (
    RLS_ORG_SETTING,
    SMARTD_ADMIN_ROLE,
    SMARTD_APP_ROLE,
    configure_connection_rls,
    is_postgres_rls_enabled,
    reset_connection_rls,
)
from local_rag.org.context import reset_active_org_id, set_active_org_id
from tests.fixture_secrets import fixture_rls_user_id

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[1] / "alembic" / "versions" / "008_row_level_security.py"
)


def test_008_migration_revision_chain() -> None:
    text = _MIGRATION_PATH.read_text(encoding="utf-8")
    assert 'revision: str = "008"' in text
    assert 'down_revision: str | None = "007"' in text
    assert "ENABLE ROW LEVEL SECURITY" in text
    assert "smartd_app" in text
    assert "smartd_admin" in text
    assert "user_org_grants_org_isolation" in text


def test_rls_enabled_when_postgres_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.delenv("POSTGRES_RLS_ENABLED", raising=False)
    assert is_postgres_rls_enabled() is True


def test_rls_disabled_by_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("POSTGRES_RLS_ENABLED", "false")
    assert is_postgres_rls_enabled() is False


def test_configure_connection_rls_sets_org_for_tenant(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.delenv("POSTGRES_RLS_ENABLED", raising=False)
    conn = MagicMock()
    token = set_active_org_id("org-a")
    try:
        configure_connection_rls(conn, bypass_rls=False)
    finally:
        reset_active_org_id(token)
    sql_calls = [str(call.args[0]) for call in conn.execute.call_args_list]
    assert any("SET LOCAL ROLE" in sql and SMARTD_APP_ROLE in sql for sql in sql_calls)
    assert any("set_config" in sql for sql in sql_calls)
    set_config_call = next(call for call in conn.execute.call_args_list if "set_config" in str(call.args[0]))
    assert set_config_call.args[1] == (RLS_ORG_SETTING, "org-a")


def test_configure_connection_rls_bypass_uses_admin_role(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    conn = MagicMock()
    configure_connection_rls(conn, bypass_rls=True)
    assert SMARTD_ADMIN_ROLE in str(conn.execute.call_args.args[0])


def test_adversarial_org_b_isolation_unit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulate org-a session: tenant setting must be org-a, not org-b."""
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    conn = MagicMock()
    token = set_active_org_id("org-a")
    try:
        configure_connection_rls(conn, bypass_rls=False)
    finally:
        reset_active_org_id(token)
    set_config_call = next(call for call in conn.execute.call_args_list if "set_config" in str(call.args[0]))
    assert set_config_call.args[1][1] == "org-a"
    assert set_config_call.args[1][1] != "org-b"


def test_reset_connection_rls_resets_role(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    conn = MagicMock()
    reset_connection_rls(conn)
    assert "RESET ROLE" in str(conn.execute.call_args.args[0])


@pytest.mark.postgres
@pytest.mark.skipif(
    not os.getenv("DATABASE_URL", "").strip(),
    reason="DATABASE_URL required for live RLS integration test",
)
def test_live_rls_user_org_grants_adversarial(monkeypatch: pytest.MonkeyPatch) -> None:
    """With org-a set, unfiltered SELECT on user_org_grants must not return org-b rows."""
    from local_rag.db.postgres import get_postgres_connection, is_postgres_store_enabled

    monkeypatch.setenv("PROJECT_STORE", "postgres")
    if not is_postgres_store_enabled():
        pytest.skip("PROJECT_STORE=postgres required")
    org_a = "rls-test-org-a"
    org_b = "rls-test-org-b"
    user_id = fixture_rls_user_id()
    with get_postgres_connection(bypass_rls=True) as conn:
        for org_id in (org_a, org_b):
            conn.execute(
                """
                INSERT INTO organizations (org_id, display_name)
                VALUES (%s, %s)
                ON CONFLICT (org_id) DO NOTHING
                """,
                (org_id, org_id),
            )
        conn.execute("DELETE FROM user_org_grants WHERE user_id = %s", (user_id,))
        conn.execute(
            "INSERT INTO user_org_grants (user_id, org_id) VALUES (%s, %s), (%s, %s)",
            (user_id, org_a, user_id, org_b),
        )
        conn.commit()
    token = set_active_org_id(org_a)
    try:
        with get_postgres_connection(bypass_rls=False) as conn:
            rows = conn.execute("SELECT org_id FROM user_org_grants").fetchall()
    finally:
        reset_active_org_id(token)
    org_ids = {str(row[0]) for row in rows}
    assert org_b not in org_ids
    assert org_a in org_ids or len(org_ids) == 0
    with get_postgres_connection(bypass_rls=True) as conn:
        conn.execute("DELETE FROM user_org_grants WHERE user_id = %s", (user_id,))
        conn.execute(
            "DELETE FROM organizations WHERE org_id IN (%s, %s)",
            (org_a, org_b),
        )
        conn.commit()
def test_041_migration_enforces_force_rls_idempotently() -> None:
    mig_path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "041_enforce_rls_all_org_tables.py"
    )
    text = mig_path.read_text(encoding="utf-8")
    assert 'revision: str = "041"' in text
    assert 'down_revision: str | None = "040"' in text
    assert "DO $$" in text
    assert "FORCE ROW LEVEL SECURITY" in text
    for table in ("organizations", "metadata_stale_projects", "api_key_audit_log", "projects", "workspace_nodes"):
        assert f'"{table}"' in text


def test_commit_and_rollback_preserving_rls_reapply_tenant_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from local_rag.db.rls import (
        RLSAwareConnection,
        commit_preserving_rls,
        rollback_preserving_rls,
        tenant_transaction,
    )

    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.delenv("POSTGRES_RLS_ENABLED", raising=False)
    conn = MagicMock()
    configure_connection_rls(conn, bypass_rls=False, org_id="org-alpha")
    conn.execute.reset_mock()

    commit_preserving_rls(conn)
    conn.commit.assert_called_once()
    sql_after_commit = [str(c.args[0]) for c in conn.execute.call_args_list]
    assert any("SET LOCAL ROLE" in s and SMARTD_APP_ROLE in s for s in sql_after_commit)
    set_cfg = next(c for c in conn.execute.call_args_list if "set_config" in str(c.args[0]))
    assert set_cfg.args[1] == (RLS_ORG_SETTING, "org-alpha")

    conn.execute.reset_mock()
    rollback_preserving_rls(conn)
    conn.rollback.assert_called_once()
    sql_after_rb = [str(c.args[0]) for c in conn.execute.call_args_list]
    assert any("SET LOCAL ROLE" in s and SMARTD_APP_ROLE in s for s in sql_after_rb)

    # RLSAwareConnection proxy transparently preserves SET LOCAL across raw conn.commit()
    wrapped = RLSAwareConnection(conn)
    conn.execute.reset_mock()
    conn.commit.reset_mock()
    wrapped.commit()
    conn.commit.assert_called_once()
    assert any("set_config" in str(c.args[0]) for c in conn.execute.call_args_list)

    # tenant_transaction commits and preserves tenant context; rolls back on error
    conn.execute.reset_mock()
    conn.commit.reset_mock()
    with tenant_transaction(wrapped):
        wrapped.execute("SELECT 1")
    conn.commit.assert_called_once()
    assert any("set_config" in str(c.args[0]) for c in conn.execute.call_args_list)

    conn.execute.reset_mock()
    conn.rollback.reset_mock()
    with pytest.raises(RuntimeError, match="boom"):
        with tenant_transaction(wrapped):
            raise RuntimeError("boom")
    conn.rollback.assert_called_once()
    assert any("set_config" in str(c.args[0]) for c in conn.execute.call_args_list)
    reset_connection_rls(wrapped)
