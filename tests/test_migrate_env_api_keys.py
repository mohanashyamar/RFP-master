"""Tests for env API key import into Postgres."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from local_rag.db.migrate_legacy import (
    _ENV_API_KEYS_MIGRATION,
    migrate_env_api_keys_to_postgres,
)
from local_rag.security.api_key_hash import hash_api_key_secret


class _FakeConn:
    def __init__(self) -> None:
        self.manifest: dict | None = None
        self.keys: dict[str, dict] = {}
        self.key_orgs: dict[int, list[tuple[str, str]]] = {}
        self._next_id = 1

    def execute(self, sql: str, params: tuple | None = None):
        sql_norm = " ".join(sql.split())
        params = params or ()
        if "FROM workspace_manifest WHERE id = 1" in sql_norm:
            if self.manifest is None:
                return _FakeRow(None)
            return _FakeRow((self.manifest, 1))
        if sql_norm.startswith("INSERT INTO workspace_manifest"):
            self.manifest = json.loads(params[0])
            return _FakeRow(None)
        if sql_norm.startswith("UPDATE workspace_manifest"):
            self.manifest = json.loads(params[0])
            return _FakeRow(None)
        if sql_norm.startswith("INSERT INTO api_keys"):
            key_hash = params[0]
            if key_hash in self.keys:
                return _FakeRow(None)
            key_id = self._next_id
            self._next_id += 1
            self.keys[key_hash] = {"id": key_id, "wildcard": params[1], "label": params[2]}
            return _FakeRow((key_id,))
        if "SELECT id FROM api_keys WHERE key_hash" in sql_norm:
            row = self.keys.get(params[0])
            return _FakeRow((row["id"],)) if row else _FakeRow(None)
        return _FakeRow(None)


class _FakeRow:
    def __init__(self, value) -> None:
        self._value = value

    def fetchone(self):
        return self._value


@pytest.fixture
def fake_conn() -> _FakeConn:
    conn = _FakeConn()
    conn.manifest = {"organizations": [], "_app_migrations": []}
    return conn


def test_migrate_env_api_keys_imports_and_marks_done(
    fake_conn: _FakeConn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "SMARTD_API_KEYS",
        json.dumps({"tenant-key": ["org-a"], "admin-key": ["*"]}),
    )
    sync_calls: list[tuple] = []

    def _sync(conn, key_id, org_ids, *, wildcard=False, org_roles=None):
        sync_calls.append((key_id, org_ids, wildcard, org_roles or {}))

    monkeypatch.setattr("local_rag.db.organization_store.sync_api_key_orgs", _sync)
    migrate_env_api_keys_to_postgres(fake_conn)
    assert len(fake_conn.keys) == 2
    assert hash_api_key_secret("tenant-key") in fake_conn.keys
    assert _ENV_API_KEYS_MIGRATION in (fake_conn.manifest or {}).get("_app_migrations", [])
    assert sync_calls


def test_migrate_env_api_keys_is_idempotent(
    fake_conn: _FakeConn,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTD_API_KEYS", json.dumps({"tenant-key": ["org-a"]}))
    monkeypatch.setattr(
        "local_rag.db.organization_store.sync_api_key_orgs",
        MagicMock(),
    )
    migrate_env_api_keys_to_postgres(fake_conn)
    first_count = len(fake_conn.keys)
    migrate_env_api_keys_to_postgres(fake_conn)
    assert len(fake_conn.keys) == first_count
