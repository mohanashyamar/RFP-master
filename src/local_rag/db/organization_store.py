"""Postgres organizations registry (FK anchor for grants, nodes, API keys)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.logger import log


@dataclass(frozen=True)
class OrganizationRow:
    org_id: str
    display_name: str
    is_active: bool



def claim_new_organization(org_id: str, display_name: str | None = None) -> bool:
    """Atomically claim a new org_id row. Returns True if inserted, False if already exists."""
    if not is_postgres_store_enabled():
        return True
    label = (display_name or org_id).strip() or org_id
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            INSERT INTO organizations (org_id, display_name, is_active)
            VALUES (%s, %s, true)
            ON CONFLICT (org_id) DO NOTHING
            RETURNING org_id
            """,
            (org_id, label),
        ).fetchone()
        conn.commit()
    return row is not None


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
    """Return whether the organization may accept traffic.

    When ``PROJECT_STORE`` is not ``postgres``, the organizations table is
    unavailable and this function returns ``True`` unless the in-memory org
    registry marks the organization as stopped.
    """
    row = get_organization(org_id)
    if row is not None:
        return row.is_active
    try:
        from local_rag.org_registry import get_org_registry

        if get_org_registry().is_org_stopped(org_id):
            return False
    except Exception:
        pass
    return True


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
        if cur.rowcount > 0:
            log.warning("[security] Org soft-deleted org_id=%s actor=system", org_id)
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
    org_roles: dict[str, str] | None = None,
) -> None:
    from local_rag.security.org_roles import API_KEY_ROLE_MEMBER, normalize_api_key_role

    conn.execute("DELETE FROM api_key_orgs WHERE key_id = %s", (key_id,))
    if wildcard or org_ids == "*" or org_ids == ["*"]:
        return
    normalized: set[str]
    if isinstance(org_ids, list):
        normalized = {str(x).strip() for x in org_ids if str(x).strip() and str(x).strip() != "*"}
    else:
        value = str(org_ids).strip()
        normalized = {value} if value and value != "*" else set()
    role_map = org_roles or {}
    for oid in sorted(normalized):
        role = normalize_api_key_role(role_map.get(oid, API_KEY_ROLE_MEMBER))
        conn.execute(
            """
            INSERT INTO api_key_orgs (key_id, org_id, role)
            VALUES (%s, %s, %s)
            ON CONFLICT (key_id, org_id) DO UPDATE SET role = EXCLUDED.role
            """,
            (key_id, oid, role),
        )
    if normalized:
        log.info(
            "[security] API key org associations synced key_id=%d keys=%d",
            key_id,
            len(normalized),
        )

def delete_organization_row(org_id: str) -> bool:
    """Remove an organization row (used for creation rollback and hard cleanup)."""
    if not is_postgres_store_enabled():
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute(
            "DELETE FROM organizations WHERE org_id = %s",
            (org_id,),
        )
        conn.commit()
        return cur.rowcount > 0
