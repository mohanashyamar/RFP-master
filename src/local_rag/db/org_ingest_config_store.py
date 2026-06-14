"""CRUD for org_ingest_config."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from local_rag.db.org_config_patch import patch_optional
from local_rag.db.org_ingest_config_types import OrgIngestConfigRow
from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled


def _extensions_from_db(raw: Any) -> tuple[str, ...] | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        parsed = json.loads(raw)
    else:
        parsed = raw
    if not isinstance(parsed, list):
        return None
    cleaned = tuple(sorted({str(item).strip().lower().lstrip(".") for item in parsed if str(item).strip()}))
    return cleaned or None


def _row_from_db(org_id: str, row: tuple[Any, ...]) -> OrgIngestConfigRow:
    return OrgIngestConfigRow(
        org_id=org_id,
        chunk_quota=int(row[0]) if row[0] is not None else None,
        max_file_bytes=int(row[1]) if row[1] is not None else None,
        max_section_bytes=int(row[2]) if row[2] is not None else None,
        max_concurrent_jobs=int(row[3]) if row[3] is not None else None,
        max_files_per_start=int(row[4]) if row[4] is not None else None,
        max_staged_bytes=int(row[5]) if row[5] is not None else None,
        allowed_extensions=_extensions_from_db(row[6]),
        updated_at=row[7],
    )


def get_org_ingest_config(org_id: str) -> OrgIngestConfigRow | None:
    if not is_postgres_store_enabled():
        return None
    oid = (org_id or "").strip()
    if not oid:
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        row = conn.execute(
            """
            SELECT chunk_quota, max_file_bytes, max_section_bytes, max_concurrent_jobs,
                   max_files_per_start, max_staged_bytes, allowed_extensions, updated_at
            FROM org_ingest_config
            WHERE org_id = %s
            """,
            (oid,),
        ).fetchone()
    if row is None:
        return None
    return _row_from_db(oid, row)


def upsert_org_ingest_config(
    org_id: str,
    *,
    chunk_quota: int | None = None,
    max_file_bytes: int | None = None,
    max_section_bytes: int | None = None,
    max_concurrent_jobs: int | None = None,
    max_files_per_start: int | None = None,
    max_staged_bytes: int | None = None,
    allowed_extensions: list[str] | None = None,
    clear_allowed_extensions: bool = False,
) -> OrgIngestConfigRow:
    if not is_postgres_store_enabled():
        raise RuntimeError("PROJECT_STORE=postgres is required for org ingest config.")
    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    existing = get_org_ingest_config(oid)
    now = datetime.now(UTC)
    ext_tuple: tuple[str, ...] | None
    if clear_allowed_extensions:
        ext_tuple = None
    elif allowed_extensions is not None:
        ext_tuple = _extensions_from_db(allowed_extensions)
    elif existing is not None:
        ext_tuple = existing.allowed_extensions
    else:
        ext_tuple = None
    ext_json = json.dumps(list(ext_tuple)) if ext_tuple else None
    values = {
        "chunk_quota": patch_optional(chunk_quota, existing, "chunk_quota"),
        "max_file_bytes": patch_optional(max_file_bytes, existing, "max_file_bytes"),
        "max_section_bytes": patch_optional(max_section_bytes, existing, "max_section_bytes"),
        "max_concurrent_jobs": patch_optional(max_concurrent_jobs, existing, "max_concurrent_jobs"),
        "max_files_per_start": patch_optional(max_files_per_start, existing, "max_files_per_start"),
        "max_staged_bytes": patch_optional(max_staged_bytes, existing, "max_staged_bytes"),
    }
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            INSERT INTO org_ingest_config (
                org_id, chunk_quota, max_file_bytes, max_section_bytes, max_concurrent_jobs,
                max_files_per_start, max_staged_bytes, allowed_extensions, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
            ON CONFLICT (org_id) DO UPDATE SET
                chunk_quota = EXCLUDED.chunk_quota,
                max_file_bytes = EXCLUDED.max_file_bytes,
                max_section_bytes = EXCLUDED.max_section_bytes,
                max_concurrent_jobs = EXCLUDED.max_concurrent_jobs,
                max_files_per_start = EXCLUDED.max_files_per_start,
                max_staged_bytes = EXCLUDED.max_staged_bytes,
                allowed_extensions = EXCLUDED.allowed_extensions,
                updated_at = EXCLUDED.updated_at
            """,
            (
                oid,
                values["chunk_quota"],
                values["max_file_bytes"],
                values["max_section_bytes"],
                values["max_concurrent_jobs"],
                values["max_files_per_start"],
                values["max_staged_bytes"],
                ext_json,
                now,
            ),
        )
        conn.commit()
    return OrgIngestConfigRow(
        org_id=oid,
        chunk_quota=values["chunk_quota"],
        max_file_bytes=values["max_file_bytes"],
        max_section_bytes=values["max_section_bytes"],
        max_concurrent_jobs=values["max_concurrent_jobs"],
        max_files_per_start=values["max_files_per_start"],
        max_staged_bytes=values["max_staged_bytes"],
        allowed_extensions=ext_tuple,
        updated_at=now,
    )


def delete_org_ingest_config(org_id: str) -> bool:
    if not is_postgres_store_enabled():
        return False
    oid = (org_id or "").strip()
    if not oid:
        return False
    with get_postgres_connection(bypass_rls=True) as conn:
        ensure_schema(conn)
        cur = conn.execute("DELETE FROM org_ingest_config WHERE org_id = %s", (oid,))
        conn.commit()
        return bool(cur.rowcount)
