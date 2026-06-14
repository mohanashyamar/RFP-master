"""CRUD for org_bm25_config."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from local_rag.db.org_config_patch import patch_field, patch_optional
from local_rag.db.org_bm25_config_types import OrgBm25ConfigRow, SUPPORTED_BM25_BACKENDS
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.db_crypto import decrypt_text, encrypt_text


def _row_from_db(org_id: str, row: tuple[Any, ...]) -> OrgBm25ConfigRow:
    return OrgBm25ConfigRow(
        org_id=org_id,
        storage_backend=str(row[0]).strip().lower() if row[0] else None,
        bucket_name=str(row[1]).strip() if row[1] else None,
        prefix=str(row[2]).strip() if row[2] else None,
        endpoint_url=str(row[3]).strip() if row[3] else None,
        credentials_enc=str(row[4]) if row[4] else None,
        updated_at=row[5],
    )


def get_org_bm25_config(org_id: str) -> OrgBm25ConfigRow | None:
    if not is_postgres_store_enabled():
        return None
    oid = (org_id or "").strip()
    if not oid:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT storage_backend, bucket_name, prefix, endpoint_url, credentials_enc, updated_at
            FROM org_bm25_config
            WHERE org_id = %s
            """,
            (oid,),
        ).fetchone()
    if row is None:
        return None
    return _row_from_db(oid, row)


def decrypt_org_bm25_credentials(row: OrgBm25ConfigRow) -> dict[str, str]:
    stored = (row.credentials_enc or "").strip()
    if not stored:
        return {}
    plain = decrypt_text(stored).strip()
    if not plain:
        return {}
    parsed = json.loads(plain)
    if not isinstance(parsed, dict):
        return {}
    return {str(k): str(v) for k, v in parsed.items()}


def _resolve_bm25_credentials(
    *,
    existing: OrgBm25ConfigRow | None,
    credentials_plain: dict[str, str] | None,
    clear_credentials: bool,
) -> str | None:
    if clear_credentials:
        return None
    if credentials_plain is not None:
        return encrypt_text(json.dumps(credentials_plain))
    if existing is not None:
        return existing.credentials_enc
    return None


def _normalize_storage_backend(
    storage_backend: str | None,
    existing: OrgBm25ConfigRow | None,
) -> str | None:
    backend_value = patch_optional(storage_backend, existing, "storage_backend")
    if backend_value is None:
        return None
    normalized = backend_value.strip().lower()
    if normalized not in SUPPORTED_BM25_BACKENDS:
        raise ValueError(f"Unsupported storage_backend: {storage_backend}")
    return normalized


def upsert_org_bm25_config(
    org_id: str,
    *,
    storage_backend: str | None = None,
    bucket_name: str | None = None,
    prefix: str | None = None,
    endpoint_url: str | None = None,
    credentials_plain: dict[str, str] | None = None,
    clear_credentials: bool = False,
) -> OrgBm25ConfigRow:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for org BM25 config.")
    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    existing = get_org_bm25_config(oid)
    now = datetime.now(UTC)
    backend_value = _normalize_storage_backend(storage_backend, existing)
    cred_enc = _resolve_bm25_credentials(
        existing=existing,
        credentials_plain=credentials_plain,
        clear_credentials=clear_credentials,
    )
    bucket_value = patch_optional(bucket_name, existing, "bucket_name")
    prefix_value = patch_optional(prefix, existing, "prefix")
    endpoint_value = patch_optional(endpoint_url, existing, "endpoint_url")
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO org_bm25_config (
                org_id, storage_backend, bucket_name, prefix, endpoint_url, credentials_enc, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (org_id) DO UPDATE SET
                storage_backend = EXCLUDED.storage_backend,
                bucket_name = EXCLUDED.bucket_name,
                prefix = EXCLUDED.prefix,
                endpoint_url = EXCLUDED.endpoint_url,
                credentials_enc = EXCLUDED.credentials_enc,
                updated_at = EXCLUDED.updated_at
            """,
            (oid, backend_value, bucket_value, prefix_value, endpoint_value, cred_enc, now),
        )
        conn.commit()
    saved = get_org_bm25_config(oid)
    if saved is None:
        raise RuntimeError("Failed to load BM25 config after upsert.")
    return saved


def delete_org_bm25_config(org_id: str) -> bool:
    if not is_postgres_store_enabled():
        return False
    oid = (org_id or "").strip()
    if not oid:
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute("DELETE FROM org_bm25_config WHERE org_id = %s", (oid,))
        conn.commit()
        return bool(cur.rowcount)


def effective_org_bm25_payload(org_id: str) -> dict[str, object]:
    row = get_org_bm25_config(org_id)
    return {
        "org_id": (org_id or "").strip(),
        "configured": row is not None,
        "storage_backend": row.storage_backend if row else None,
        "bucket_name": row.bucket_name if row else None,
        "prefix": row.prefix if row else None,
        "endpoint_url": row.endpoint_url if row else None,
        "has_credentials": bool(row and row.credentials_enc),
    }
