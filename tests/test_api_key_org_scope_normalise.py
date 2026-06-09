"""API key org scope normalization (P3-02)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from local_rag.security.postgres_api_keys import (
    _normalize_org_scope,
    _scope_from_parts,
    _write_audit_log,
)

_MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "009_api_key_org_scope_normalise.py"
)


def test_009_migration_revision_chain() -> None:
    text = _MIGRATION_PATH.read_text(encoding="utf-8")
    assert 'revision: str = "009"' in text
    assert 'down_revision: Union[str, None] = "008"' in text
    assert "DROP COLUMN IF EXISTS org_scope" in text
    assert "org_scope_wildcard" in text


def test_normalize_org_scope_wildcard() -> None:
    wildcard, org_ids = _normalize_org_scope("*")
    assert wildcard is True
    assert org_ids == []


def test_normalize_org_scope_list() -> None:
    wildcard, org_ids = _normalize_org_scope(["org-a", "org-b"])
    assert wildcard is False
    assert org_ids == ["org-a", "org-b"]


def test_scope_from_parts() -> None:
    assert _scope_from_parts(wildcard=True, org_ids=[]) == frozenset({"*"})
    assert _scope_from_parts(wildcard=False, org_ids=["org-a"]) == frozenset({"org-a"})


def test_api_key_create_request_prefers_org_ids() -> None:
    from api.routes.admin_keys import ApiKeyCreateRequest

    req = ApiKeyCreateRequest(org_ids=["org-a", "org-b"])
    assert req.resolved_org_scope() == ["org-a", "org-b"]


def test_api_key_create_request_legacy_org_scope() -> None:
    from api.routes.admin_keys import ApiKeyCreateRequest

    req = ApiKeyCreateRequest(org_scope=["org-a"])
    assert req.resolved_org_scope() == ["org-a"]


def test_grant_org_audit_events_are_per_org() -> None:
    conn = MagicMock()
    _write_audit_log(
        conn,
        key_id=7,
        action="grant_org",
        actor_user_id=None,
        actor_ip="127.0.0.1",
        org_id="org-a",
    )
    sql, params = conn.execute.call_args.args
    assert "org_id" in sql
    assert params == (7, "grant_org", None, "127.0.0.1", "org-a")


def test_schema_sql_api_keys_has_no_org_scope_column() -> None:
    from local_rag.db import schema_sql

    assert "org_scope JSONB" not in schema_sql.API_KEYS_TABLE
    assert "org_scope_wildcard" in schema_sql.API_KEYS_TABLE
