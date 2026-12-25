"""Postgres-backed vector database catalog (credentials and provisioning)."""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Sequence

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.db.vector_db_catalog_types import (
    VectorDbCatalogError,
    VectorDbCatalogRow,
    VectorDbHosting,
    VectorDbNotFoundError,
    VectorDbStatus,
    VectorDbType,
)
from local_rag.db_crypto import decrypt_text, encrypt_text
from local_rag.logger import log

_VALID_DB_TYPES = frozenset({item.value for item in VectorDbType})
_VALID_HOSTING = frozenset({item.value for item in VectorDbHosting})
_VALID_STATUS = frozenset({item.value for item in VectorDbStatus})


def is_vector_db_catalog_enabled() -> bool:
    if not is_postgres_store_enabled():
        return False
    try:
        import psycopg_pool  # noqa: F401
    except ImportError:
        return False
    return True


def _enum_value(raw: Any, enum_cls: type) -> Any:
    if raw is None:
        raise VectorDbCatalogError("Missing enum value in catalog row.")
    return enum_cls(str(raw))


def _extra_config(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        if isinstance(parsed, dict):
            return dict(parsed)
    return {}


def _row_from_record(record: Sequence[Any]) -> VectorDbCatalogRow:
    return VectorDbCatalogRow(
        id=str(record[0]),
        org_id=str(record[1]) if record[1] is not None else None,
        db_type=_enum_value(record[2], VectorDbType),
        hosting=_enum_value(record[3], VectorDbHosting),
        status=_enum_value(record[4], VectorDbStatus),
        display_name=str(record[5]) if record[5] is not None else None,
        endpoint=str(record[6]) if record[6] is not None else None,
        port=int(record[7]) if record[7] is not None else None,
        api_key_enc=str(record[8]) if record[8] is not None else None,
        connection_string_enc=str(record[9]) if record[9] is not None else None,
        collection_name=str(record[10]) if record[10] is not None else None,
        extra_config=_extra_config(record[11]),
        is_default=bool(record[12]),
        error_message=str(record[13]) if record[13] is not None else None,
        created_at=record[14],
        activated_at=record[15],
        updated_at=record[16],
    )


_CATALOG_SELECT = """
SELECT
    id, org_id, db_type, hosting, status, display_name, endpoint, port,
    api_key_enc, connection_string_enc, collection_name, extra_config,
    is_default, error_message, created_at, activated_at, updated_at
FROM vector_db_catalog
"""


def _org_scope_clause(org_id: str | None) -> tuple[str, tuple[Any, ...]]:
    if org_id is None:
        return "org_id IS NULL", ()
    oid = (org_id or "").strip()
    if not oid:
        return "org_id IS NULL", ()
    return "org_id = %s", (oid,)


def _fetch_rows(
    conn: Any,
    *,
    where_sql: str = "",
    params: tuple[Any, ...] = (),
    order_sql: str = "ORDER BY created_at DESC",
) -> list[VectorDbCatalogRow]:
    query = f"{_CATALOG_SELECT} {where_sql} {order_sql}".strip()
    rows = conn.execute(query, params).fetchall()
    return [_row_from_record(row) for row in rows]


def list_vector_db_rows(
    *,
    org_id: str | None = None,
    status: VectorDbStatus | None = None,
    vendor_only: bool = False,
) -> list[VectorDbCatalogRow]:
    if not is_vector_db_catalog_enabled():
        return []
    clauses: list[str] = []
    params: list[Any] = []
    if vendor_only or org_id is None:
        scope_sql, scope_params = _org_scope_clause(None if vendor_only else org_id)
    else:
        scope_sql, scope_params = _org_scope_clause(org_id)
    if scope_sql:
        clauses.append(scope_sql)
        params.extend(scope_params)
    if status is not None:
        clauses.append("status = %s")
        params.append(status.value)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        return _fetch_rows(conn, where_sql=where_sql, params=tuple(params))


def get_vector_db_row_by_id(catalog_id: str) -> VectorDbCatalogRow | None:
    if not is_vector_db_catalog_enabled() or not catalog_id:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = _fetch_rows(conn, where_sql="WHERE id = %s", params=(catalog_id,))
    return rows[0] if rows else None


def get_active_vector_db(org_id: str | None) -> VectorDbCatalogRow | None:
    """Return default active row for org scope, falling back to vendor default."""
    if not is_vector_db_catalog_enabled():
        return None
    oid = (org_id or "").strip()
    if oid:
        row = _get_scoped_default(oid)
        if row is not None:
            return row
    return _get_scoped_default(None)


def _get_scoped_default(org_id: str | None) -> VectorDbCatalogRow | None:
    scope_sql, scope_params = _org_scope_clause(org_id)
    where_sql = f"WHERE {scope_sql} AND status = %s AND is_default = true"
    params = (*scope_params, VectorDbStatus.ACTIVE.value)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = _fetch_rows(conn, where_sql=where_sql, params=params)
    return rows[0] if rows else None


def _get_scoped_default_any_status(org_id: str | None) -> VectorDbCatalogRow | None:
    scope_sql, scope_params = _org_scope_clause(org_id)
    where_sql = f"WHERE {scope_sql} AND is_default = true"
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        rows = _fetch_rows(conn, where_sql=where_sql, params=scope_params)
    return rows[0] if rows else None


def _clear_default_for_scope(conn: Any, org_id: str | None, db_type: str) -> None:
    scope_sql, scope_params = _org_scope_clause(org_id)
    conn.execute(
        f"""
        UPDATE vector_db_catalog
        SET is_default = false, updated_at = now()
        WHERE {scope_sql} AND db_type = %s AND is_default = true
        """,
        (*scope_params, db_type),
    )


def insert_vector_db_row_from_vendor(
    *,
    org_id: str,
    vendor: VectorDbCatalogRow,
) -> VectorDbCatalogRow:
    """Create org-scoped row copying encrypted credentials from a vendor row."""
    if not is_vector_db_catalog_enabled():
        raise VectorDbCatalogError("Vector DB catalog requires PROJECT_STORE=postgres and DATABASE_URL.")
    oid = (org_id or "").strip()
    if not oid:
        raise VectorDbCatalogError("org_id is required.")
    catalog_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    config_json = json.dumps(dict(vendor.extra_config))
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        _clear_default_for_scope(conn, oid, vendor.db_type.value)
        conn.execute(
            """
            INSERT INTO vector_db_catalog (
                id, org_id, db_type, hosting, status, display_name, endpoint, port,
                api_key_enc, connection_string_enc, collection_name, extra_config,
                is_default, activated_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s::jsonb,
                %s, %s
            )
            """,
            (
                catalog_id,
                oid,
                vendor.db_type.value,
                VectorDbHosting.VENDOR.value,
                VectorDbStatus.PENDING.value,
                vendor.display_name,
                vendor.endpoint,
                vendor.port,
                vendor.api_key_enc,
                vendor.connection_string_enc,
                vendor.collection_name,
                config_json,
                True,
                now,
            ),
        )
        conn.commit()
    row = get_vector_db_row_by_id(catalog_id)
    if row is None:
        raise VectorDbCatalogError("Failed to load org vector DB catalog row.")
    return row


def insert_vector_db_row(
    *,
    db_type: str,
    hosting: str,
    org_id: str | None = None,
    display_name: str | None = None,
    endpoint: str | None = None,
    port: int | None = None,
    api_key_plain: str | None = None,
    connection_string_plain: str | None = None,
    collection_name: str | None = None,
    extra_config: dict[str, Any] | None = None,
    is_default: bool = False,
    status: VectorDbStatus = VectorDbStatus.ACTIVE,
) -> VectorDbCatalogRow:
    if not is_vector_db_catalog_enabled():
        raise VectorDbCatalogError("Vector DB catalog requires PROJECT_STORE=postgres and DATABASE_URL.")
    normalized_type = (db_type or "").strip().lower()
    normalized_hosting = (hosting or "").strip().lower()
    if normalized_type not in _VALID_DB_TYPES:
        raise VectorDbCatalogError(f"Invalid db_type: {db_type!r}")
    if normalized_hosting not in _VALID_HOSTING:
        raise VectorDbCatalogError(f"Invalid hosting: {hosting!r}")
    catalog_id = str(uuid.uuid4())
    api_key_enc = encrypt_text(api_key_plain) if api_key_plain else None
    connection_string_enc = encrypt_text(connection_string_plain) if connection_string_plain else None
    now = datetime.now(timezone.utc)
    activated_at = now if status == VectorDbStatus.ACTIVE else None
    config_json = json.dumps(extra_config or {})
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        if is_default:
            _clear_default_for_scope(conn, org_id, normalized_type)
        conn.execute(
            """
            INSERT INTO vector_db_catalog (
                id, org_id, db_type, hosting, status, display_name, endpoint, port,
                api_key_enc, connection_string_enc, collection_name, extra_config,
                is_default, activated_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s::jsonb,
                %s, %s
            )
            """,
            (
                catalog_id,
                org_id,
                normalized_type,
                normalized_hosting,
                status.value,
                display_name,
                endpoint,
                port,
                api_key_enc,
                connection_string_enc,
                collection_name,
                config_json,
                is_default,
                activated_at,
            ),
        )
        conn.commit()
    row = get_vector_db_row_by_id(catalog_id)
    if row is None:
        raise VectorDbCatalogError("Failed to load inserted vector DB catalog row.")
    log.info(
        "[vector_db_catalog] insert id=%s org_id=%s db_type=%s hosting=%s",
        catalog_id,
        org_id,
        normalized_type,
        normalized_hosting,
    )
    return row


def set_vector_db_status(
    catalog_id: str,
    status: VectorDbStatus,
    *,
    error_message: str | None = None,
) -> VectorDbCatalogRow | None:
    if not is_vector_db_catalog_enabled():
        return None
    now = datetime.now(timezone.utc)
    activated_at = now if status == VectorDbStatus.ACTIVE else None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE vector_db_catalog
            SET status = %s,
                error_message = %s,
                activated_at = COALESCE(%s, activated_at),
                updated_at = now()
            WHERE id = %s
            """,
            (status.value, error_message, activated_at, catalog_id),
        )
        conn.commit()
    return get_vector_db_row_by_id(catalog_id)


def update_vector_db_credentials(
    catalog_id: str,
    *,
    api_key_plain: str | None = None,
    connection_string_plain: str | None = None,
    endpoint: str | None = None,
    port: int | None = None,
    collection_name: str | None = None,
    extra_config: dict[str, Any] | None = None,
) -> VectorDbCatalogRow | None:
    row = get_vector_db_row_by_id(catalog_id)
    if row is None:
        raise VectorDbNotFoundError(f"Vector DB catalog row not found: {catalog_id!r}")
    api_key_enc = encrypt_text(api_key_plain) if api_key_plain else row.api_key_enc
    connection_string_enc = (
        encrypt_text(connection_string_plain)
        if connection_string_plain
        else row.connection_string_enc
    )
    merged_config = dict(row.extra_config)
    if extra_config:
        merged_config.update(extra_config)
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE vector_db_catalog
            SET api_key_enc = %s,
                connection_string_enc = %s,
                endpoint = COALESCE(%s, endpoint),
                port = COALESCE(%s, port),
                collection_name = COALESCE(%s, collection_name),
                extra_config = %s::jsonb,
                updated_at = now()
            WHERE id = %s
            """,
            (
                api_key_enc,
                connection_string_enc,
                endpoint,
                port,
                collection_name,
                json.dumps(merged_config),
                catalog_id,
            ),
        )
        conn.commit()
    return get_vector_db_row_by_id(catalog_id)


def delete_vector_db_row(catalog_id: str) -> bool:
    if not is_vector_db_catalog_enabled():
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute("DELETE FROM vector_db_catalog WHERE id = %s", (catalog_id,))
        conn.commit()
        return cur.rowcount > 0


def decrypt_vector_db_api_key(row: VectorDbCatalogRow) -> str:
    stored = (row.api_key_enc or "").strip()
    if not stored:
        return ""
    return decrypt_text(stored)


def decrypt_vector_db_connection_string(row: VectorDbCatalogRow) -> str:
    stored = (row.connection_string_enc or "").strip()
    if not stored:
        return ""
    return decrypt_text(stored)


def ensure_vendor_pgvector_default() -> VectorDbCatalogRow | None:
    """Seed vendor-default pgvector row when catalog is empty."""
    if not is_vector_db_catalog_enabled():
        return None
    existing = get_active_vector_db(None)
    if existing is not None:
        return existing
    dsn = os.getenv("PGVECTOR_DSN", "").strip() or os.getenv("DATABASE_URL", "").strip()
    if not dsn:
        log.warning("[vector_db_catalog] skip vendor seed — no PGVECTOR_DSN or DATABASE_URL")
        return None
    row = _get_scoped_default_any_status(None)
    if row is not None and row.status == VectorDbStatus.DEACTIVATED:
        return None
    if row is not None and row.status not in {VectorDbStatus.PENDING, VectorDbStatus.FAILED}:
        return None
    if row is None:
        row = insert_vector_db_row(
            db_type=VectorDbType.PGVECTOR.value,
            hosting=VectorDbHosting.VENDOR.value,
            org_id=None,
            display_name="Platform pgvector",
            connection_string_plain=dsn,
            extra_config={"table": os.getenv("PGVECTOR_TABLE", "kb_chunks").strip() or "kb_chunks"},
            is_default=True,
            status=VectorDbStatus.PENDING,
        )
    from local_rag.db.vector_db_catalog_bootstrap import bootstrap_pgvector_schema_for_dsn

    try:
        bootstrap_pgvector_schema_for_dsn(dsn)
    except Exception:
        set_vector_db_status(row.id, VectorDbStatus.FAILED, error_message="pgvector schema bootstrap failed")
        raise
    return set_vector_db_status(row.id, VectorDbStatus.ACTIVE)
