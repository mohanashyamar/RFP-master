"""CRUD for org_custom_roles."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from local_rag.db.org_custom_roles_types import KNOWN_PERMISSIONS, OrgCustomRoleRow
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled


def _permissions_from_db(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        parsed = json.loads(raw)
    else:
        parsed = raw
    if not isinstance(parsed, list):
        return ()
    values = tuple(sorted({str(item).strip() for item in parsed if str(item).strip() in KNOWN_PERMISSIONS}))
    return values


def _row_from_db(row: tuple[Any, ...]) -> OrgCustomRoleRow:
    return OrgCustomRoleRow(
        id=str(row[0]),
        org_id=str(row[1]),
        role_key=str(row[2]),
        display_name=str(row[3]),
        permissions=_permissions_from_db(row[4]),
        created_at=row[5],
        updated_at=row[6],
    )


def list_org_custom_roles(org_id: str) -> list[OrgCustomRoleRow]:
    if not is_postgres_store_enabled():
        return []
    oid = (org_id or "").strip()
    if not oid:
        return []
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            """
            SELECT id, org_id, role_key, display_name, permissions, created_at, updated_at
            FROM org_custom_roles
            WHERE org_id = %s
            ORDER BY role_key ASC
            """,
            (oid,),
        ).fetchall()
    return [_row_from_db(row) for row in rows]


def get_org_custom_role(org_id: str, role_key: str) -> OrgCustomRoleRow | None:
    if not is_postgres_store_enabled():
        return None
    oid = (org_id or "").strip()
    key = (role_key or "").strip().lower()
    if not oid or not key:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT id, org_id, role_key, display_name, permissions, created_at, updated_at
            FROM org_custom_roles
            WHERE org_id = %s AND role_key = %s
            """,
            (oid, key),
        ).fetchone()
    if row is None:
        return None
    return _row_from_db(row)


def create_org_custom_role(
    org_id: str,
    *,
    role_key: str,
    display_name: str,
    permissions: list[str],
) -> OrgCustomRoleRow:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for org custom roles.")
    oid = (org_id or "").strip()
    key = (role_key or "").strip().lower()
    name = (display_name or "").strip()
    if not oid or not key or not name:
        raise ValueError("org_id, role_key, and display_name are required")
    if key in {"member", "org_admin"}:
        raise ValueError("role_key cannot shadow built-in roles")
    perms = sorted({str(p).strip() for p in permissions if str(p).strip() in KNOWN_PERMISSIONS})
    now = datetime.now(UTC)
    role_id = str(uuid.uuid4())
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO org_custom_roles (id, org_id, role_key, display_name, permissions, created_at, updated_at)
            VALUES (%s::uuid, %s, %s, %s, %s::jsonb, %s, %s)
            """,
            (role_id, oid, key, name, json.dumps(perms), now, now),
        )
        conn.commit()
    created = get_org_custom_role(oid, key)
    if created is None:
        raise RuntimeError("Failed to load custom role after create.")
    return created


def update_org_custom_role(
    org_id: str,
    role_key: str,
    *,
    display_name: str | None = None,
    permissions: list[str] | None = None,
) -> OrgCustomRoleRow:
    existing = get_org_custom_role(org_id, role_key)
    if existing is None:
        raise ValueError("Custom role not found.")
    name = (display_name if display_name is not None else existing.display_name).strip()
    if not name:
        raise ValueError("display_name is required")
    perms = (
        sorted({str(p).strip() for p in permissions if str(p).strip() in KNOWN_PERMISSIONS})
        if permissions is not None
        else list(existing.permissions)
    )
    now = datetime.now(UTC)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE org_custom_roles
            SET display_name = %s, permissions = %s::jsonb, updated_at = %s
            WHERE org_id = %s AND role_key = %s
            """,
            (name, json.dumps(perms), now, org_id, role_key),
        )
        conn.commit()
    updated = get_org_custom_role(org_id, role_key)
    if updated is None:
        raise RuntimeError("Failed to load custom role after update.")
    return updated


def delete_org_custom_role(org_id: str, role_key: str) -> bool:
    if not is_postgres_store_enabled():
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute(
            "DELETE FROM org_custom_roles WHERE org_id = %s AND role_key = %s",
            (org_id, role_key),
        )
        conn.commit()
        return bool(cur.rowcount)


def effective_org_custom_role_payload(row: OrgCustomRoleRow) -> dict[str, object]:
    return {
        "id": row.id,
        "org_id": row.org_id,
        "role_key": row.role_key,
        "display_name": row.display_name,
        "permissions": list(row.permissions),
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
