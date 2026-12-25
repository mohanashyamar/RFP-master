"""Dual-backend persistence for connector sources (PostgreSQL with RLS + SQLite fallback)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from local_rag.connectors.base import SUPPORTED_CONNECTOR_TYPES, ConnectorConfig, SyncCursor
from local_rag.connectors.credentials import (
    decrypt_credentials,
    encrypt_credentials,
    redact_config_secrets,
    redact_credentials,
)
from local_rag.connectors.store_sqlite import parse_json_field, sqlite_conn
from local_rag.db.postgres import get_postgres_connection, is_postgres_store_enabled


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_public_connector(row: Any) -> dict[str, Any]:
    """Convert a DB row to an API-safe dict with strictly masked credentials."""
    creds_enc = str(row["credentials_enc"] or "")
    creds_masked: dict[str, str] = {}
    if creds_enc:
        try:
            creds_masked = redact_credentials(decrypt_credentials(creds_enc))
        except Exception:
            creds_masked = {"credentials": "••••••••"}
    cfg = parse_json_field(row["config_json"], {})
    cursor = parse_json_field(row["cursor_json"], {})
    return {
        "connector_id": str(row["connector_id"]),
        "org_id": str(row["org_id"]),
        "project_id": str(row["project_id"]),
        "connector_type": str(row["connector_type"]),
        "name": str(row["name"]),
        "config": redact_config_secrets(cfg if isinstance(cfg, dict) else {}),
        "credentials_masked": creds_masked,
        "has_credentials": bool(creds_enc),
        "enabled": bool(row["enabled"]),
        "sync_interval_minutes": int(row["sync_interval_minutes"] or 0),
        "cursor": cursor if isinstance(cursor, dict) else {},
        "last_sync_status": str(row["last_sync_status"] or "never"),
        "last_sync_at": str(row["last_sync_at"] or ""),
        "created_by": str(row["created_by"] or ""),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def _row_to_runtime_config(row: Any) -> ConnectorConfig:
    """Convert a DB row to an internal ConnectorConfig with decrypted credentials."""
    creds_enc = str(row["credentials_enc"] or "")
    creds = decrypt_credentials(creds_enc) if creds_enc else {}
    cfg = parse_json_field(row["config_json"], {})
    cursor = SyncCursor.from_dict(parse_json_field(row["cursor_json"], {}))
    return ConnectorConfig(
        connector_id=str(row["connector_id"]),
        org_id=str(row["org_id"]),
        project_id=str(row["project_id"]),
        connector_type=str(row["connector_type"]),
        name=str(row["name"]),
        config=cfg if isinstance(cfg, dict) else {},
        credentials=creds,
        enabled=bool(row["enabled"]),
        sync_interval_minutes=int(row["sync_interval_minutes"] or 0),
        cursor=cursor,
    )


def create_connector_source(
    *,
    org_id: str,
    project_id: str,
    connector_type: str,
    name: str,
    config: dict[str, Any] | None = None,
    credentials: dict[str, Any] | None = None,
    enabled: bool = True,
    sync_interval_minutes: int = 0,
    created_by: str = "",
) -> dict[str, Any]:
    ctype = str(connector_type or "").strip().lower()
    if ctype not in SUPPORTED_CONNECTOR_TYPES:
        raise ValueError(f"Unsupported connector_type: {connector_type!r}")
    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("Connector name is required.")

    connector_id = f"conn_{uuid.uuid4().hex[:16]}"
    now = _now_iso()
    cfg_json = json.dumps(config or {}, ensure_ascii=False)
    creds_enc = encrypt_credentials(credentials or {})
    interval = max(0, int(sync_interval_minutes or 0))

    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.connector_sources (
                        connector_id, org_id, project_id, connector_type, name,
                        config_json, credentials_enc, enabled, sync_interval_minutes,
                        cursor_json, last_sync_status, created_by, created_at, updated_at
                    ) VALUES (
                        %s, %s, %s, %s, %s,
                        %s::jsonb, %s, %s, %s,
                        '{}'::jsonb, 'never', %s, %s, %s
                    )
                    RETURNING *
                    """,
                    (
                        connector_id, org_id, project_id, ctype, clean_name,
                        cfg_json, creds_enc, bool(enabled), interval,
                        created_by, now, now,
                    ),
                )
                row = cur.fetchone()
            conn.commit()
        return _row_to_public_connector(row)

    with sqlite_conn(project_id) as conn:
        conn.execute(
            """
            INSERT INTO connector_sources (
                connector_id, org_id, project_id, connector_type, name,
                config_json, credentials_enc, enabled, sync_interval_minutes,
                cursor_json, last_sync_status, last_sync_at, created_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', 'never', '', ?, ?, ?)
            """,
            (
                connector_id, org_id, project_id, ctype, clean_name,
                cfg_json, creds_enc, 1 if enabled else 0, interval,
                created_by, now, now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM connector_sources WHERE connector_id = ? AND org_id = ? AND project_id = ?",
            (connector_id, org_id, project_id),
        ).fetchone()
    return _row_to_public_connector(row)


def list_connector_sources(*, org_id: str, project_id: str) -> list[dict[str, Any]]:
    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT * FROM public.connector_sources
                    WHERE org_id = %s AND project_id = %s
                    ORDER BY created_at DESC
                    """,
                    (org_id, project_id),
                )
                rows = cur.fetchall()
        return [_row_to_public_connector(r) for r in rows]

    with sqlite_conn(project_id) as conn:
        rows = conn.execute(
            """
            SELECT * FROM connector_sources
            WHERE org_id = ? AND project_id = ?
            ORDER BY created_at DESC
            """,
            (org_id, project_id),
        ).fetchall()
    return [_row_to_public_connector(r) for r in rows]


def _fetch_connector_row(*, org_id: str, project_id: str, connector_id: str) -> Any | None:
    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT * FROM public.connector_sources
                    WHERE connector_id = %s AND org_id = %s AND project_id = %s
                    """,
                    (connector_id, org_id, project_id),
                )
                return cur.fetchone()

    with sqlite_conn(project_id) as conn:
        return conn.execute(
            """
            SELECT * FROM connector_sources
            WHERE connector_id = ? AND org_id = ? AND project_id = ?
            """,
            (connector_id, org_id, project_id),
        ).fetchone()


def get_connector_source(*, org_id: str, project_id: str, connector_id: str) -> dict[str, Any] | None:
    row = _fetch_connector_row(org_id=org_id, project_id=project_id, connector_id=connector_id)
    return _row_to_public_connector(row) if row is not None else None


def get_connector_runtime_config(
    *,
    org_id: str,
    project_id: str,
    connector_id: str,
) -> ConnectorConfig | None:
    row = _fetch_connector_row(org_id=org_id, project_id=project_id, connector_id=connector_id)
    return _row_to_runtime_config(row) if row is not None else None


def update_connector_source(
    *,
    org_id: str,
    project_id: str,
    connector_id: str,
    name: str | None = None,
    config: dict[str, Any] | None = None,
    credentials: dict[str, Any] | None = None,
    enabled: bool | None = None,
    sync_interval_minutes: int | None = None,
) -> dict[str, Any] | None:
    existing = _fetch_connector_row(org_id=org_id, project_id=project_id, connector_id=connector_id)
    if existing is None:
        return None

    new_name = str(name).strip() if name is not None else str(existing["name"])
    if not new_name:
        raise ValueError("Connector name cannot be empty.")

    new_cfg = config if config is not None else parse_json_field(existing["config_json"], {})
    if credentials is not None:
        existing_creds = decrypt_credentials(str(existing["credentials_enc"] or "")) if existing["credentials_enc"] else {}
        merged_creds = dict(existing_creds)
        for k, v in credentials.items():
            if v is not None and str(v) != "":
                merged_creds[str(k)] = v
        new_creds_enc = encrypt_credentials(merged_creds)
    else:
        new_creds_enc = str(existing["credentials_enc"] or "")

    new_enabled = bool(enabled) if enabled is not None else bool(existing["enabled"])
    new_interval = (
        max(0, int(sync_interval_minutes))
        if sync_interval_minutes is not None
        else int(existing["sync_interval_minutes"] or 0)
    )
    now = _now_iso()
    cfg_json = json.dumps(new_cfg, ensure_ascii=False)

    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE public.connector_sources
                    SET name = %s, config_json = %s::jsonb, credentials_enc = %s,
                        enabled = %s, sync_interval_minutes = %s, updated_at = %s
                    WHERE connector_id = %s AND org_id = %s AND project_id = %s
                    RETURNING *
                    """,
                    (
                        new_name, cfg_json, new_creds_enc,
                        new_enabled, new_interval, now,
                        connector_id, org_id, project_id,
                    ),
                )
                row = cur.fetchone()
            conn.commit()
        return _row_to_public_connector(row) if row is not None else None

    with sqlite_conn(project_id) as conn:
        conn.execute(
            """
            UPDATE connector_sources
            SET name = ?, config_json = ?, credentials_enc = ?,
                enabled = ?, sync_interval_minutes = ?, updated_at = ?
            WHERE connector_id = ? AND org_id = ? AND project_id = ?
            """,
            (
                new_name, cfg_json, new_creds_enc,
                1 if new_enabled else 0, new_interval, now,
                connector_id, org_id, project_id,
            ),
        )
        row = conn.execute(
            "SELECT * FROM connector_sources WHERE connector_id = ? AND org_id = ? AND project_id = ?",
            (connector_id, org_id, project_id),
        ).fetchone()
    return _row_to_public_connector(row) if row is not None else None


def update_connector_sync_state(
    *,
    org_id: str,
    project_id: str,
    connector_id: str,
    cursor: SyncCursor,
    status: str,
    synced_at: str | None = None,
) -> None:
    now = synced_at or _now_iso()
    cursor_json = json.dumps(cursor.to_dict(), ensure_ascii=False)
    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE public.connector_sources
                    SET cursor_json = %s::jsonb, last_sync_status = %s, last_sync_at = %s, updated_at = %s
                    WHERE connector_id = %s AND org_id = %s AND project_id = %s
                    """,
                    (cursor_json, status, now, now, connector_id, org_id, project_id),
                )
            conn.commit()
        return

    with sqlite_conn(project_id) as conn:
        conn.execute(
            """
            UPDATE connector_sources
            SET cursor_json = ?, last_sync_status = ?, last_sync_at = ?, updated_at = ?
            WHERE connector_id = ? AND org_id = ? AND project_id = ?
            """,
            (cursor_json, status, now, now, connector_id, org_id, project_id),
        )


def delete_connector_source(*, org_id: str, project_id: str, connector_id: str) -> bool:
    if is_postgres_store_enabled():
        with get_postgres_connection(org_id=org_id) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    DELETE FROM public.connector_sources
                    WHERE connector_id = %s AND org_id = %s AND project_id = %s
                    """,
                    (connector_id, org_id, project_id),
                )
                deleted = cur.rowcount > 0
            conn.commit()
        return deleted

    with sqlite_conn(project_id) as conn:
        cur = conn.execute(
            """
            DELETE FROM connector_sources
            WHERE connector_id = ? AND org_id = ? AND project_id = ?
            """,
            (connector_id, org_id, project_id),
        )
        return cur.rowcount > 0
