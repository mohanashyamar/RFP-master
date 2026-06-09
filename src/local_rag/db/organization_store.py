"""Postgres organizations registry (FK anchor for grants, nodes, API keys)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled


@dataclass(frozen=True)
class OrganizationRow:
    org_id: str
    display_name: str
    is_active: bool


def ensure_organization(org_id: str, display_name: str | None = None) -> None:
    if not is_postgres_store_enabled():
        return
    label = (display_name or org_id).strip() or org_id
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO organizations (org_id, display_name, is_active)
            VALUES (%s, %s, true)
            ON CONFLICT (org_id) DO UPDATE
            SET display_name = EXCLUDED.display_name
            WHERE organizations.is_active = true
            """,
            (org_id, label),
        )
        conn.commit()


def get_organization(org_id: str) -> OrganizationRow | None:
    if not is_postgres_store_enabled():
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT org_id, display_name, is_active
            FROM organizations
            WHERE org_id = %s
            """,
            (org_id,),
        ).fetchone()
    if row is None:
        return None
    return OrganizationRow(org_id=str(row[0]), display_name=str(row[1]), is_active=bool(row[2]))


def is_org_active(org_id: str) -> bool:
    row = get_organization(org_id)
    if row is None:
        return True
    return row.is_active


def soft_delete_organization(org_id: str) -> bool:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for organization soft-delete.")
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute(
            """
            UPDATE organizations
            SET is_active = false
            WHERE org_id = %s AND is_active = true
            """,
            (org_id,),
        )
        conn.commit()
        return cur.rowcount > 0


def inactive_org_ids() -> set[str]:
    if not is_postgres_store_enabled():
        return set()
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            "SELECT org_id FROM organizations WHERE is_active = false"
        ).fetchall()
    return {str(row[0]) for row in rows}


def sync_api_key_orgs(
    conn: Any,
    key_id: int,
    org_ids: list[str] | str,
    *,
    wildcard: bool = False,
) -> None:
    conn.execute("DELETE FROM api_key_orgs WHERE key_id = %s", (key_id,))
    if wildcard or org_ids == "*" or org_ids == ["*"]:
        return
    normalized: set[str]
    if isinstance(org_ids, list):
        normalized = {str(x).strip() for x in org_ids if str(x).strip() and str(x).strip() != "*"}
    else:
        value = str(org_ids).strip()
        normalized = {value} if value and value != "*" else set()
    for oid in sorted(normalized):
        conn.execute(
            """
            INSERT INTO api_key_orgs (key_id, org_id)
            VALUES (%s, %s)
            ON CONFLICT (key_id, org_id) DO NOTHING
            """,
            (key_id, oid),
        )
