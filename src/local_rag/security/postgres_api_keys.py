"""Postgres-backed API key registry (hashed secrets)."""

from __future__ import annotations

import json
import os
from typing import Any

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.security.api_key_hash import hash_api_key_secret


def _parse_org_scope(payload: Any) -> frozenset[str]:
    if payload == "*" or payload == ["*"]:
        return frozenset({"*"})
    if isinstance(payload, list):
        return frozenset(str(x).strip() for x in payload if str(x).strip())
    return frozenset()


def load_postgres_api_keys() -> dict[str, frozenset[str]]:
    """Return registry keyed by key_hash (use hash lookup at authenticate time)."""
    if not is_postgres_store_enabled():
        return {}
    try:
        registry: dict[str, frozenset[str]] = {}
        with get_postgres_connection() as conn:
            ensure_schema(conn)
            rows = conn.execute(
                "SELECT key_hash, org_scope FROM api_keys"
            ).fetchall()
            for key_hash, org_scope in rows:
                payload = org_scope
                if isinstance(payload, str):
                    payload = json.loads(payload)
                registry[str(key_hash)] = _parse_org_scope(payload)
        return registry
    except Exception:
        return {}


def insert_api_key(
    key_secret: str,
    org_scope: list[str] | str,
    *,
    label: str | None = None,
) -> str:
    """Persist hashed key; returns key_hash."""
    import json as json_mod

    scope_payload: Any = org_scope if org_scope != "*" else "*"
    key_hash = hash_api_key_secret(key_secret)
    with get_postgres_connection() as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO api_keys (key_hash, org_scope, label)
            VALUES (%s, %s::jsonb, %s)
            ON CONFLICT (key_hash) DO UPDATE
            SET org_scope = EXCLUDED.org_scope, label = EXCLUDED.label
            """,
            (key_hash, json_mod.dumps(scope_payload), label),
        )
        conn.commit()
    return key_hash


def delete_api_key_by_secret(key_secret: str) -> bool:
    key_hash = hash_api_key_secret(key_secret)
    with get_postgres_connection() as conn:
        ensure_schema(conn)
        cur = conn.execute("DELETE FROM api_keys WHERE key_hash = %s", (key_hash,))
        conn.commit()
        return cur.rowcount > 0
