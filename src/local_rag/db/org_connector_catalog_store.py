"""CRUD for org_connector_catalog."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from local_rag.db.org_connector_catalog_types import (
    OrgConnectorCatalogRow,
    SUPPORTED_CONNECTOR_TYPES,
)
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.db_crypto import decrypt_text, encrypt_text

_CONNECTOR_NOT_FOUND = "Connector not found."


def _config_from_db(raw: Any) -> dict[str, Any]:
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        parsed = json.loads(raw)
        return dict(parsed) if isinstance(parsed, dict) else {}
    return {}


def _row_from_db(row: tuple[Any, ...]) -> OrgConnectorCatalogRow:
    return OrgConnectorCatalogRow(
        id=str(row[0]),
        org_id=str(row[1]),
        connector_type=str(row[2]),
        display_name=str(row[3]),
        config=_config_from_db(row[4]),
        credentials_enc=str(row[5]) if row[5] else None,
        enabled=bool(row[6]),
        last_synced_at=row[7],
        error_message=str(row[8]) if row[8] else None,
        created_at=row[9],
        updated_at=row[10],
    )


def _select_columns() -> str:
    return """
        id, org_id, connector_type, display_name, config, credentials_enc,
        enabled, last_synced_at, error_message, created_at, updated_at
    """


def list_org_connectors(org_id: str) -> list[OrgConnectorCatalogRow]:
    if not is_postgres_store_enabled():
        return []
    oid = (org_id or "").strip()
    if not oid:
        return []
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            f"""
            SELECT {_select_columns()}
            FROM org_connector_catalog
            WHERE org_id = %s
            ORDER BY display_name ASC, created_at ASC
            """,
            (oid,),
        ).fetchall()
    return [_row_from_db(row) for row in rows]


def get_org_connector(org_id: str, connector_id: str) -> OrgConnectorCatalogRow | None:
    if not is_postgres_store_enabled():
        return None
    oid = (org_id or "").strip()
    cid = (connector_id or "").strip()
    if not oid or not cid:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            f"""
            SELECT {_select_columns()}
            FROM org_connector_catalog
            WHERE org_id = %s AND id = %s::uuid
            """,
            (oid, cid),
        ).fetchone()
    if row is None:
        return None
    return _row_from_db(row)


def decrypt_org_connector_credentials(row: OrgConnectorCatalogRow) -> dict[str, Any]:
    stored = (row.credentials_enc or "").strip()
    if not stored:
        return {}
    plain = decrypt_text(stored).strip()
    if not plain:
        return {}
    parsed = json.loads(plain)
    return dict(parsed) if isinstance(parsed, dict) else {}


def create_org_connector(
    org_id: str,
    *,
    connector_type: str,
    display_name: str,
    config: dict[str, Any] | None = None,
    credentials_plain: dict[str, Any] | None = None,
    enabled: bool = True,
) -> OrgConnectorCatalogRow:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for org connectors.")
    oid = (org_id or "").strip()
    ctype = (connector_type or "").strip().lower()
    name = (display_name or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    if ctype not in SUPPORTED_CONNECTOR_TYPES:
        raise ValueError(f"Unsupported connector_type: {connector_type}")
    if not name:
        raise ValueError("display_name is required")
    now = datetime.now(UTC)
    connector_id = str(uuid.uuid4())
    config_json = json.dumps(config or {})
    cred_enc = encrypt_text(json.dumps(credentials_plain or {})) if credentials_plain else None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO org_connector_catalog (
                id, org_id, connector_type, display_name, config, credentials_enc,
                enabled, created_at, updated_at
            )
            VALUES (%s::uuid, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)
            """,
            (connector_id, oid, ctype, name, config_json, cred_enc, enabled, now, now),
        )
        conn.commit()
    created = get_org_connector(oid, connector_id)
    if created is None:
        raise RuntimeError("Failed to load connector after create.")
    return created


def update_org_connector(
    org_id: str,
    connector_id: str,
    *,
    display_name: str | None = None,
    config: dict[str, Any] | None = None,
    enabled: bool | None = None,
) -> OrgConnectorCatalogRow:
    existing = get_org_connector(org_id, connector_id)
    if existing is None:
        raise ValueError(_CONNECTOR_NOT_FOUND)
    now = datetime.now(UTC)
    name = (display_name if display_name is not None else existing.display_name).strip()
    if not name:
        raise ValueError("display_name is required")
    cfg = config if config is not None else existing.config
    enabled_value = enabled if enabled is not None else existing.enabled
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE org_connector_catalog
            SET display_name = %s,
                config = %s::jsonb,
                enabled = %s,
                updated_at = %s
            WHERE org_id = %s AND id = %s::uuid
            """,
            (name, json.dumps(cfg), enabled_value, now, org_id, connector_id),
        )
        conn.commit()
    updated = get_org_connector(org_id, connector_id)
    if updated is None:
        raise RuntimeError("Failed to load connector after update.")
    return updated


def patch_org_connector_credentials(
    org_id: str,
    connector_id: str,
    *,
    credentials_plain: dict[str, Any] | None = None,
    clear_credentials: bool = False,
) -> OrgConnectorCatalogRow:
    existing = get_org_connector(org_id, connector_id)
    if existing is None:
        raise ValueError(_CONNECTOR_NOT_FOUND)
    now = datetime.now(UTC)
    if clear_credentials:
        cred_enc = None
    elif credentials_plain is not None:
        cred_enc = encrypt_text(json.dumps(credentials_plain))
    else:
        cred_enc = existing.credentials_enc
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE org_connector_catalog
            SET credentials_enc = %s, updated_at = %s
            WHERE org_id = %s AND id = %s::uuid
            """,
            (cred_enc, now, org_id, connector_id),
        )
        conn.commit()
    updated = get_org_connector(org_id, connector_id)
    if updated is None:
        raise RuntimeError("Failed to load connector after credential patch.")
    return updated


def record_org_connector_sync(
    org_id: str,
    connector_id: str,
    *,
    error_message: str | None = None,
) -> OrgConnectorCatalogRow:
    existing = get_org_connector(org_id, connector_id)
    if existing is None:
        raise ValueError(_CONNECTOR_NOT_FOUND)
    now = datetime.now(UTC)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE org_connector_catalog
            SET last_synced_at = %s,
                error_message = %s,
                updated_at = %s
            WHERE org_id = %s AND id = %s::uuid
            """,
            (now, error_message, now, org_id, connector_id),
        )
        conn.commit()
    updated = get_org_connector(org_id, connector_id)
    if updated is None:
        raise RuntimeError("Failed to load connector after sync.")
    return updated


def delete_org_connector(org_id: str, connector_id: str) -> bool:
    if not is_postgres_store_enabled():
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute(
            "DELETE FROM org_connector_catalog WHERE org_id = %s AND id = %s::uuid",
            (org_id, connector_id),
        )
        conn.commit()
        return bool(cur.rowcount)


def effective_org_connector_payload(row: OrgConnectorCatalogRow) -> dict[str, object]:
    return {
        "id": row.id,
        "org_id": row.org_id,
        "connector_type": row.connector_type,
        "display_name": row.display_name,
        "config": dict(row.config),
        "has_credentials": bool(row.credentials_enc),
        "enabled": row.enabled,
        "last_synced_at": row.last_synced_at.isoformat() if row.last_synced_at else None,
        "error_message": row.error_message,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
