"""Regression tests for Wave 1 (Sections 1-3) Expert Gap Audit fixes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi import HTTPException, Response
from starlette.requests import Request


def _refresh_request() -> Request:
    """Minimal ASGI request for direct calls to the refresh route (body token skips cookies)."""
    return Request({"type": "http", "method": "POST", "path": "/api/auth/refresh", "headers": [], "query_string": b""})

from local_rag.db import postgres as pg_mod
from local_rag.db.rls import (
    commit_preserving_rls,
    configure_connection_rls,
    get_connection_rls_context,
    reset_connection_rls,
)


# ---------------------------------------------------------------------------
# Fix #1, #3, #4: Section 1 — RLS preservation, aborted-tx RESET ROLE, commit
# ---------------------------------------------------------------------------


def test_ensure_schema_preserves_tenant_rls_never_elevates(monkeypatch) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("POSTGRES_RLS_ENABLED", "1")
    monkeypatch.setattr(pg_mod, "_schema_ready", False)
    monkeypatch.setattr(pg_mod, "is_alembic_schema_applied", lambda conn: True)
    monkeypatch.setattr(pg_mod, "grant_runtime_roles", lambda conn: None)
    monkeypatch.setattr("local_rag.db.project_org_repair.repair_project_org_ids", lambda conn: None)
    monkeypatch.setattr("local_rag.db.migrate_legacy.migrate_legacy_api_keys", lambda conn: None)
    monkeypatch.setattr("local_rag.db.migrate_legacy.migrate_legacy_workspace_nodes", lambda conn: None)
    monkeypatch.setattr("local_rag.db.migrate_legacy.migrate_env_api_keys_to_postgres", lambda conn: None)

    executed: list[tuple] = []

    class FakeConn:
        def execute(self, sql, params=None):
            executed.append((sql, params))
            if isinstance(sql, str) and "pg_roles" in sql and "session_user" in sql:
                # Legacy superuser login: (session_user, rolsuper, rolbypassrls)
                return MagicMock(fetchone=lambda: ("smartd", True, True))
            return MagicMock(fetchone=lambda: (1,))

        def commit(self):
            executed.append(("COMMIT", None))

    conn = FakeConn()
    configure_connection_rls(conn, bypass_rls=False, org_id="org-tenant-a")
    pg_mod.ensure_schema(conn)

    # After ensure_schema, connection MUST still be smartd_app for org-tenant-a, never smartd_admin!
    assert get_connection_rls_context(conn) == (False, "org-tenant-a")
    role_calls = [sql for sql, _ in executed if isinstance(sql, str) and sql.startswith("SET LOCAL ROLE")]
    assert role_calls[-1] == "SET LOCAL ROLE smartd_app"
    assert "SET LOCAL ROLE smartd_admin" not in role_calls
    reset_connection_rls(conn)


def test_reset_connection_rls_handles_aborted_transaction_without_masking(monkeypatch) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("POSTGRES_RLS_ENABLED", "1")

    calls: list[str] = []

    class AbortedConn:
        info = SimpleNamespace(transaction_status=SimpleNamespace(name="INERROR"))

        def rollback(self):
            calls.append("ROLLBACK")
            self.info = SimpleNamespace(transaction_status=SimpleNamespace(name="IDLE"))

        def execute(self, sql, params=None):
            if self.info.transaction_status.name == "INERROR":
                raise RuntimeError("InFailedSqlTransaction")
            calls.append(sql)

    conn = AbortedConn()
    reset_connection_rls(conn)
    assert calls == ["ROLLBACK", "RESET ROLE"]


def test_commit_preserving_rls_reapplies_local_role_and_org(monkeypatch) -> None:
    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("POSTGRES_RLS_ENABLED", "1")

    events: list[tuple] = []

    class FakeConn:
        def execute(self, sql, params=None):
            events.append((sql, params))

        def commit(self):
            events.append(("COMMIT", None))

    conn = FakeConn()
    configure_connection_rls(conn, bypass_rls=False, org_id="org-42")
    events.clear()
    commit_preserving_rls(conn)

    assert events[0] == ("COMMIT", None)
    assert events[1][0] == "SET LOCAL ROLE smartd_app"
    assert events[2][1] == ("app.current_org_id", "org-42")
    reset_connection_rls(conn)


# ---------------------------------------------------------------------------
# Fix #2: Migration 037 covers remaining org-scoped tables
# ---------------------------------------------------------------------------


def test_migration_037_enables_and_forces_rls_on_remaining_org_tables() -> None:
    from pathlib import Path

    mig_path = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "037_rls_remaining_org_tables.py"
    text = mig_path.read_text(encoding="utf-8")
    assert 'revision: str = "037"' in text
    assert 'down_revision: str | None = "036"' in text
    for tbl in (
        "data_audit_log",
        "ingest_documents",
        "org_security_config",
        "org_webhook_config",
        "org_connector_catalog",
        "model_catalog",
        "vector_db_catalog",
    ):
        assert f'"{tbl}"' in text
    assert "ENABLE ROW LEVEL SECURITY" in text
    assert "FORCE ROW LEVEL SECURITY" in text


# ---------------------------------------------------------------------------
# Fix #5: Deactivated users & revoked org grants revoke Personal API Keys
# ---------------------------------------------------------------------------


def test_deactivate_user_revokes_personal_api_keys_and_invalidates_cache(monkeypatch) -> None:
    from local_rag.security import user_store

    executed_sql: list[str] = []

    class FakeConn:
        def execute(self, sql, params=None):
            executed_sql.append(str(sql))
            return MagicMock(fetchone=lambda: (2,))

        def commit(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(user_store, "_require_postgres", lambda: None)
    monkeypatch.setattr(user_store, "get_postgres_connection", lambda **kw: FakeConn())
    monkeypatch.setattr(user_store, "ensure_schema", lambda conn: None)
    monkeypatch.setattr(user_store, "bump_token_version", lambda uid: 2)
    inv_calls: list[bool] = []
    monkeypatch.setattr(
        "local_rag.security.api_key_cache.invalidate_api_key_cache",
        lambda: inv_calls.append(True),
    )

    user_store.deactivate_user("00000000-0000-0000-0000-000000000001")
    assert any("UPDATE api_keys" in s and "SET revoked_at = now()" in s for s in executed_sql)
    assert len(inv_calls) == 1


def test_postgres_api_keys_predicate_enforces_user_is_active() -> None:
    from local_rag.security.postgres_api_keys import _active_key_predicate

    pred = _active_key_predicate()
    assert "u.is_active = true" in pred


# ---------------------------------------------------------------------------
# Fix #6: Inverted ttl <= 0 cache bug + Redis version invalidation
# ---------------------------------------------------------------------------


def test_user_scope_cache_ttl_zero_disables_caching(monkeypatch) -> None:
    from local_rag.security import user_scope_cache as usc

    monkeypatch.setenv("USER_SCOPE_CACHE_TTL_SECONDS", "0")
    monkeypatch.delenv("REDIS_URL", raising=False)
    usc.invalidate_user_scope_cache()

    calls = 0

    def loader(uid: str):
        nonlocal calls
        calls += 1
        return usc.UserScopeSnapshot(
            is_active=(calls == 1),
            is_platform_admin=False,
            org_roles={"org-a": "member"},
            token_version=calls,
        )

    s1 = usc.load_user_scope_snapshot("u1", loader=loader)
    s2 = usc.load_user_scope_snapshot("u1", loader=loader)
    assert calls == 2
    assert s1 is not None and s1.is_active is True
    assert s2 is not None and s2.is_active is False


def test_api_key_cache_ttl_zero_disables_caching(monkeypatch) -> None:
    from local_rag.security import api_key_cache as akc

    monkeypatch.setenv("API_KEY_CACHE_TTL_SECONDS", "0")
    monkeypatch.delenv("REDIS_URL", raising=False)
    akc.invalidate_api_key_cache()

    calls = 0

    def loader():
        nonlocal calls
        calls += 1
        return {f"hash-{calls}": frozenset({"org-a"})}

    r1 = akc.load_cached_postgres_api_keys(loader)
    r2 = akc.load_cached_postgres_api_keys(loader)
    assert calls == 2
    assert "hash-1" in r1
    assert "hash-2" in r2


# ---------------------------------------------------------------------------
# Fix #7: Concurrent /api/auth/refresh replay & reuse detection
# ---------------------------------------------------------------------------


def test_refresh_token_reuse_revokes_all_sessions(monkeypatch) -> None:
    from api.routes import auth as auth_routes

    monkeypatch.setattr(auth_routes, "_ensure_identity_ready", lambda: None)
    record = SimpleNamespace(
        id="tok-1",
        user_id="user-1",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        revoked_at=None,
    )
    user = SimpleNamespace(id="user-1", is_active=True)
    monkeypatch.setattr(auth_routes, "get_refresh_token_by_plaintext", lambda tok: record)
    monkeypatch.setattr(auth_routes, "get_user_by_id", lambda uid: user)
    # Simulate losing a concurrent race: revoke_refresh_token returns False
    monkeypatch.setattr(auth_routes, "revoke_refresh_token", lambda tok: False)

    revoked_all: list[str] = []
    bumped: list[str] = []
    monkeypatch.setattr(
        "local_rag.security.user_store.revoke_all_refresh_tokens_for_user",
        lambda uid: revoked_all.append(uid) or 1,
    )
    monkeypatch.setattr(
        "local_rag.security.user_store.bump_token_version",
        lambda uid: bumped.append(uid) or 2,
    )

    with pytest.raises(HTTPException) as exc_info:
        auth_routes.refresh_tokens(
            _refresh_request(),
            Response(),
            auth_routes.RefreshRequest(refresh_token="stolen-refresh-token-123456"),
        )
    assert exc_info.value.status_code == 401
    assert revoked_all == ["user-1"]
    assert bumped == ["user-1"]


# ---------------------------------------------------------------------------
# Fix #8: must_change_password (age) & mfa_enrollment_required on MCP + REST
# ---------------------------------------------------------------------------


def test_mcp_resolve_bearer_auth_blocks_must_change_password_and_mfa(monkeypatch) -> None:
    from local_rag.security import http_request_auth as hra
    from local_rag.security.jwt_auth import AccessTokenClaims
    from local_rag.security.user_scope_cache import UserScopeSnapshot

    claims = AccessTokenClaims(user_id="u1", jti="j1", token_version=1, is_platform_admin=False, exp=9999999999)
    monkeypatch.setattr(hra, "resolve_bearer_claims", lambda headers: claims)
    monkeypatch.setattr(
        hra,
        "load_user_scope_snapshot",
        lambda uid: UserScopeSnapshot(
            is_active=True,
            is_platform_admin=False,
            org_roles={"org-a": "member"},
            token_version=1,
            must_change_password=True,
        ),
    )
    monkeypatch.setattr(hra, "get_user_by_id", lambda uid: SimpleNamespace(id="u1", email="u1@example.com"))
    monkeypatch.setattr("local_rag.security.auth_policy.password_change_required_for_age", lambda u: False)
    monkeypatch.setattr("local_rag.security.auth_policy.mfa_enrollment_required", lambda u: False)

    assert hra.resolve_bearer_auth({"Authorization": "Bearer fake"}) is None

    # Clear must_change_password, enable mfa_enrollment_required -> still blocked
    monkeypatch.setattr(
        hra,
        "load_user_scope_snapshot",
        lambda uid: UserScopeSnapshot(
            is_active=True,
            is_platform_admin=False,
            org_roles={"org-a": "member"},
            token_version=1,
            must_change_password=False,
        ),
    )
    monkeypatch.setattr("local_rag.security.auth_policy.mfa_enrollment_required", lambda u: True)
    assert hra.resolve_bearer_auth({"Authorization": "Bearer fake"}) is None


def test_rest_middleware_blocks_expired_password_age(monkeypatch) -> None:
    from api.middleware import api_key as mw
    from local_rag.security.jwt_auth import AccessTokenClaims
    from local_rag.security.user_scope_cache import UserScopeSnapshot

    claims = AccessTokenClaims(user_id="u1", jti="j1", token_version=1, is_platform_admin=False, exp=9999999999)
    monkeypatch.setattr(
        mw,
        "load_user_scope_snapshot",
        lambda uid: UserScopeSnapshot(
            is_active=True,
            is_platform_admin=False,
            org_roles={"org-a": "member"},
            token_version=1,
            must_change_password=False,
        ),
    )
    monkeypatch.setattr(mw, "get_user_by_id", lambda uid: SimpleNamespace(id="u1", email="u1@example.com"))
    monkeypatch.setattr("local_rag.security.auth_policy.password_change_required_for_age", lambda u: True)

    resp = mw._password_change_required_response("/api/projects", claims)
    assert resp is not None
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Fix #9: DNS rebinding TOCTOU IP pinning in egress_policy.py
# ---------------------------------------------------------------------------


def test_egress_pin_request_rewrites_host_and_preserves_sni_and_host_header() -> None:
    from local_rag.security.egress_policy import _pin_request_to_ip

    req = httpx.Request("POST", "https://hooks.example.com:8443/ingest")
    pinned = _pin_request_to_ip(req, hostname="hooks.example.com", pinned_ip="93.184.216.34")
    assert pinned.url.host == "93.184.216.34"
    assert pinned.url.port == 8443
    assert pinned.headers["host"] == "hooks.example.com:8443"
    assert pinned.extensions.get("sni_hostname") == "hooks.example.com"


# ---------------------------------------------------------------------------
# Fix #10: Concurrent create_organization slug collision never rolls back winner
# ---------------------------------------------------------------------------


def test_create_organization_losing_race_does_not_rollback_winner(monkeypatch) -> None:
    from local_rag.workspace import org as ws_org
    from local_rag.workspace.schema import WorkspaceManifest

    monkeypatch.setattr(ws_org, "load_workspace", lambda **kw: WorkspaceManifest(schema_version=3, organizations=[], nodes=[]))
    monkeypatch.setattr("local_rag.db.postgres.is_postgres_store_enabled", lambda: True)
    monkeypatch.setattr("local_rag.db.organization_store.claim_new_organization", lambda oid, name: False)

    rollback_called: list[str] = []
    monkeypatch.setattr(ws_org, "rollback_created_organization", lambda oid, **kw: rollback_called.append(oid))

    with pytest.raises(ValueError, match="Organization already exists"):
        ws_org.create_organization(display_name="Acme Corp", org_id="acme")
    assert rollback_called == []


# ---------------------------------------------------------------------------
# Fix #11: Synchronous tracked org deletion (no fire-and-forget daemon thread)
# ---------------------------------------------------------------------------


def test_admin_soft_delete_runs_synchronous_tracked_purge(monkeypatch) -> None:
    from api.services import org_deletion
    from local_rag.org.cleanup import OrgCleanupReport

    monkeypatch.setattr(org_deletion, "is_postgres_store_enabled", lambda: True)
    fake_manifest = MagicMock()
    fake_manifest.organization_by_id.return_value = SimpleNamespace(id="org-del", display_name="Org Del")
    monkeypatch.setattr(org_deletion, "load_workspace", lambda: fake_manifest)
    monkeypatch.setattr(org_deletion, "project_ids_for_org", lambda oid, manifest=None: ["p1"])
    monkeypatch.setattr(org_deletion, "ensure_organization", lambda oid, name: None)
    monkeypatch.setattr(org_deletion, "soft_delete_organization", lambda oid: True)

    fake_registry = MagicMock()
    fake_registry.is_org_running.return_value = False
    monkeypatch.setattr("api.services.org_runtime.get_org_registry_service", lambda: fake_registry)
    monkeypatch.setattr("local_rag.security.postgres_api_keys.revoke_api_keys_for_org", lambda oid: 3)
    monkeypatch.setattr("local_rag.security.api_key_cache.invalidate_api_key_cache", lambda: None)

    fake_report = OrgCleanupReport(
        org_id="org-del",
        cancelled_ingests=1,
        deleted_ingest_documents=4,
        purged_bm25=True,
        purged_query_cache=True,
        purged_uploads=True,
        vector_purge={"backend": "pgvector", "collections": ["c1"], "deleted_chunks": 10},
        errors=[],
    )
    monkeypatch.setattr(org_deletion, "purge_org_data_for_deletion", lambda *a, **kw: fake_report)

    res = org_deletion.admin_soft_delete_organization("org-del")
    assert res["status"] == "inactive"
    assert res["revoked_keys"] == 3
    assert res["purge_errors"] == []
    assert res["purge"]["cancelled_ingests"] == 1
    assert res["purge"]["deleted_ingest_documents"] == 4
