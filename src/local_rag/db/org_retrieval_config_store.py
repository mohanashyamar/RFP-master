"""CRUD for org_retrieval_config."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from local_rag.db.org_retrieval_config_types import ORG_RETRIEVAL_TUNING_KEYS, OrgRetrievalConfigRow
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled


def _values_from_db(raw: Any) -> dict[str, str]:
    if raw is None:
        return {}
    if isinstance(raw, str):
        parsed = json.loads(raw)
    else:
        parsed = raw
    if not isinstance(parsed, dict):
        return {}
    return {
        str(key): str(value).strip()
        for key, value in parsed.items()
        if str(key) in ORG_RETRIEVAL_TUNING_KEYS and str(value).strip()
    }


def _sanitize_values(values: dict[str, str] | None) -> dict[str, str]:
    if not values:
        return {}
    return {
        str(key): str(value).strip()
        for key, value in values.items()
        if str(key) in ORG_RETRIEVAL_TUNING_KEYS and str(value).strip()
    }


def get_org_retrieval_config(org_id: str) -> OrgRetrievalConfigRow | None:
    if not is_postgres_store_enabled():
        return None
    oid = (org_id or "").strip()
    if not oid:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            "SELECT values, updated_at FROM org_retrieval_config WHERE org_id = %s",
            (oid,),
        ).fetchone()
    if row is None:
        return None
    return OrgRetrievalConfigRow(
        org_id=oid,
        values=_values_from_db(row[0]),
        updated_at=row[1],
    )


def upsert_org_retrieval_config(
    org_id: str,
    *,
    values: dict[str, str] | None = None,
    merge: bool = True,
) -> OrgRetrievalConfigRow:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for org retrieval config.")
    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    incoming = _sanitize_values(values)
    existing = get_org_retrieval_config(oid)
    if merge and existing is not None:
        merged = dict(existing.values)
        merged.update(incoming)
        stored_values = merged
    else:
        stored_values = incoming
    now = datetime.now(UTC)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO org_retrieval_config (org_id, values, updated_at)
            VALUES (%s, %s::jsonb, %s)
            ON CONFLICT (org_id) DO UPDATE SET
                values = EXCLUDED.values,
                updated_at = EXCLUDED.updated_at
            """,
            (oid, json.dumps(stored_values), now),
        )
        conn.commit()
    saved = get_org_retrieval_config(oid)
    if saved is None:
        raise RuntimeError("Failed to load retrieval config after upsert.")
    return saved


def delete_org_retrieval_config(org_id: str) -> bool:
    if not is_postgres_store_enabled():
        return False
    oid = (org_id or "").strip()
    if not oid:
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute("DELETE FROM org_retrieval_config WHERE org_id = %s", (oid,))
        conn.commit()
        return bool(cur.rowcount)
