"""Regression tests for database provisioning and migrations."""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_STORE_TABLES = (
    "workspace_manifest",
    "workspace_nodes",
    "projects",
    "api_keys",
    "users",
    "user_org_grants",
    "organizations",
    "org_sso_config",
    "sso_login_attempts",
    "saml_seen_assertions",
    "org_invitations",
    "vector_db_catalog",
    "vector_backend_config",
    "ingest_documents",
    "model_catalog",
    "kb_chunks",
    "kb_vector_indexes",
)


def test_runtime_role_migrations_regrant_without_revoke() -> None:
    main = (_ROOT / "alembic" / "versions" / "030_regrant_runtime_roles.py").read_text(encoding="utf-8")
    vector = (_ROOT / "alembic_vector" / "versions" / "008_vector_runtime_roles.py").read_text(encoding="utf-8")
    assert 'down_revision: str | None = "029"' in main
    assert "ALTER DEFAULT PRIVILEGES" in main
    assert "REVOKE" not in main
    assert 'down_revision: str | None = "007"' in vector
    assert "CREATE ROLE smartd_app NOLOGIN NOINHERIT" in vector


def test_explicit_vector_url_is_not_replaced_by_env() -> None:
    from alembic_vector.dsn import vector_migration_url

    chosen = vector_migration_url(
        "postgresql+psycopg://byod/customer",
        pgvector_dsn="postgresql://platform/smartd",
        database_url="postgresql://platform/smartd",
    )
    assert chosen == "postgresql+psycopg://byod/customer"
    fallback = vector_migration_url(
        "driver://user:pass@localhost/dbname",
        pgvector_dsn="postgresql://platform/smartd",
        database_url="",
    )
    assert fallback.startswith("postgresql+psycopg://platform/smartd")


def test_alembic_runner_fails_when_ini_missing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from local_rag.db import alembic_runner

    monkeypatch.setattr(alembic_runner, "is_postgres_store_enabled", lambda: True)
    monkeypatch.delenv("ALEMBIC_SKIP", raising=False)
    monkeypatch.setattr(
        alembic_runner.Path,
        "resolve",
        lambda self: tmp_path / "src" / "local_rag" / "db" / "alembic_runner.py",
    )
    with pytest.raises(RuntimeError, match="alembic.ini not found"):
        alembic_runner.run_alembic_upgrade()


def test_ensure_schema_raises_when_not_migrated(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.db import postgres

    monkeypatch.setattr(postgres, "_schema_ready", False)
    monkeypatch.setattr(postgres, "is_alembic_schema_applied", lambda _conn: False)
    with pytest.raises(RuntimeError, match="not migrated"):
        postgres.ensure_schema(object())


def test_set_role_failure_is_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.db.rls import configure_connection_rls

    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.delenv("POSTGRES_RLS_ENABLED", raising=False)
    conn = MagicMock()
    conn.execute.side_effect = Exception("permission denied")
    with pytest.raises(RuntimeError, match="smartd_app"):
        configure_connection_rls(conn, bypass_rls=False)


def test_project_store_bypasses_rls_only_without_org(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.project.postgres_store import PostgresProjectStore

    conn = MagicMock()
    conn.execute.return_value.fetchall.return_value = [("kb-a",)]
    ctx = MagicMock()
    ctx.__enter__.return_value = conn
    ctx.__exit__.return_value = False
    monkeypatch.setattr("local_rag.project.postgres_store.get_active_org_id", lambda: None)
    with patch("local_rag.project.postgres_store.get_postgres_connection", return_value=ctx, autospec=True) as connect:
        with patch("local_rag.project.postgres_store.ensure_schema", autospec=True):
            assert PostgresProjectStore().list_ids() == ["kb-a"]
    connect.assert_called_once_with(bypass_rls=True)

    monkeypatch.setattr("local_rag.project.postgres_store.get_active_org_id", lambda: "org-a")
    with patch("local_rag.project.postgres_store.get_postgres_connection", return_value=ctx, autospec=True) as connect:
        with patch("local_rag.project.postgres_store.ensure_schema", autospec=True):
            PostgresProjectStore().list_ids()
    connect.assert_called_once_with(bypass_rls=False)


def test_qdrant_index_cache_is_scoped_by_endpoint() -> None:
    from local_rag.index.dense import qdrant_client_helpers as helpers

    helpers.reset_qdrant_payload_index_cache()
    first = SimpleNamespace(init_options={"url": "http://qdrant-a:6333"}, create_payload_index=MagicMock())
    second = SimpleNamespace(init_options={"url": "http://qdrant-b:6333"}, create_payload_index=MagicMock())
    helpers.ensure_qdrant_payload_indexes(first, "kb")
    helpers.ensure_qdrant_payload_indexes(second, "kb")
    assert first.create_payload_index.call_count == len(helpers._PAYLOAD_INDEX_FIELDS)
    assert second.create_payload_index.call_count == len(helpers._PAYLOAD_INDEX_FIELDS)
    helpers.reset_qdrant_payload_index_cache()


def test_chroma_provision_raises_when_tenant_stays_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.vectorstore.chroma_client import provision_org_chroma

    monkeypatch.setenv("CHROMA_HOST", "chroma.test")
    admin = MagicMock()
    admin.get_tenant.side_effect = Exception("missing")
    admin.create_tenant.side_effect = Exception("denied")
    with patch("local_rag.vectorstore.chroma_client._admin_client", return_value=admin, autospec=True):
        with pytest.raises(RuntimeError, match="tenant"):
            provision_org_chroma("org-a")


def test_catalog_finalize_marks_failed_then_raises() -> None:
    from api.services import vector_db_catalog_service as service
    from local_rag.db.vector_db_catalog_types import VectorDbStatus, VectorDbType

    row = SimpleNamespace(id="cat-1", db_type=VectorDbType.PGVECTOR)
    with patch.object(service, "bootstrap_pgvector_for_catalog_row", side_effect=RuntimeError("boom"), autospec=True):
        with patch.object(service, "set_vector_db_status", autospec=True) as set_status:
            with pytest.raises(RuntimeError, match="boom"):
                service._finalize_catalog_row(row)
    set_status.assert_called_once_with(
        "cat-1",
        VectorDbStatus.FAILED,
        error_message="vector database bootstrap failed",
    )


def test_bm25_failure_does_not_complete_migration(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from api.services.vector_migration import VectorDatabaseMigrator

    migrator = VectorDatabaseMigrator(
        job_id="job-bm25",
        org_id="org-a",
        source_backend="chroma",
        target_backend="pgvector",
        collection_name="demo_kb",
    )
    monkeypatch.setattr(migrator, "_rebuild_bm25_sidecars", MagicMock(side_effect=RuntimeError("bm25")))
    monkeypatch.setattr(migrator, "_write_manifest_backends", MagicMock())
    with patch("api.services.vector_migration.upsert_vector_backend_config", autospec=True) as upsert:
        with pytest.raises(RuntimeError, match="bm25"):
            migrator._activate_target_sync()
    assert migrator._write_manifest_backends.call_args_list[-1].args[0] == "chroma"
    assert all(call.kwargs.get("status") != "COMPLETE" for call in upsert.call_args_list)


def _created_tables() -> set[str]:
    names: set[str] = set()
    for folder in ("alembic/versions", "alembic_vector/versions"):
        for path in sorted((_ROOT / folder).glob("*.py")):
            text = path.read_text(encoding="utf-8")
            names.update(re.findall(r"CREATE TABLE(?: IF NOT EXISTS)? ([a-z_]+)", text))
    return names


def _queried_tables() -> set[str]:
    names: set[str] = set()
    roots = (_ROOT / "src" / "local_rag", _ROOT / "api")
    sql_chunk = re.compile(r'"""(.*?)"""|\'\'\'(.*?)\'\'\'|"([^"\n]*(?:SELECT|INSERT|UPDATE|DELETE)[^"\n]*)"', re.IGNORECASE | re.DOTALL)
    table_ref = re.compile(r"\b(?:FROM|INTO|UPDATE|JOIN)\s+([a-z_]+)\b", re.IGNORECASE)
    skip = {"select", "where", "set", "only", "lateral"}
    for root in roots:
        for path in root.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            for chunk in sql_chunk.findall(text):
                sql = next(part for part in chunk if part)
                if not re.search(r"\b(?:SELECT|INSERT|UPDATE|DELETE)\b", sql, re.IGNORECASE):
                    continue
                for match in table_ref.findall(sql):
                    if match.lower() not in skip:
                        names.add(match.lower())
    return names


def test_alembic_head_creates_tables_queried_by_stores() -> None:
    created = _created_tables()
    missing_known = [table for table in _STORE_TABLES if table not in created]
    assert missing_known == []
    schema_sql = (_ROOT / "src" / "local_rag" / "db" / "schema_sql.py").read_text(encoding="utf-8")
    schema_tables = set(re.findall(r"CREATE TABLE(?: IF NOT EXISTS)? ([a-z_]+)", schema_sql))
    missing_schema = sorted(schema_tables - created)
    assert missing_schema == []
    queried = _queried_tables()
    assert "projects" in queried
    assert "kb_chunks" in created
    known = set(_STORE_TABLES) | schema_tables
    missing_queried = sorted(table for table in queried if table in known and table not in created)
    assert missing_queried == []


def test_pgvector_bootstrap_fails_without_connection_string() -> None:
    from local_rag.db.vector_db_catalog_bootstrap import bootstrap_pgvector_for_catalog_row
    from local_rag.db.vector_db_catalog_types import VectorDbType

    row = SimpleNamespace(db_type=VectorDbType.PGVECTOR, connection_string_enc="")
    with patch(
        "local_rag.db.vector_db_catalog_store.decrypt_vector_db_connection_string",
        return_value="",
        autospec=True,
    ):
        with pytest.raises(RuntimeError, match="connection string"):
            bootstrap_pgvector_for_catalog_row(row)


def test_migration_boot_fails_when_alembic_exits_nonzero(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from api.migration_boot import migrate_before_import

    monkeypatch.setenv("PROJECT_STORE", "postgres")
    monkeypatch.setenv("DATABASE_URL", "postgresql://smartd@127.0.0.1/smartd")
    monkeypatch.delenv("ALEMBIC_SKIP", raising=False)

    class FakeConn:
        def execute(self, *_args, **_kwargs):
            return self

        def fetchone(self):
            return ("smartd", "127.0.0.1", 5432)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("psycopg.connect", lambda _dsn: FakeConn())
    monkeypatch.setattr(
        "api.migration_boot.subprocess.run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=1),
    )
    with pytest.raises(RuntimeError, match="alembic.ini"):
        migrate_before_import(tmp_path)


def test_postgres_statefulset_runs_as_image_user() -> None:
    text = (_ROOT / "k8s" / "postgres-statefulset.yaml").read_text(encoding="utf-8")
    assert "runAsUser: 999" in text
    assert "fsGroup: 999" in text
    assert "runAsUser: 10001" not in text
