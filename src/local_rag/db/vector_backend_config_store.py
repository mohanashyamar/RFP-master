"""Persistence for per-org vector backend configuration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from local_rag.db.postgres import get_postgres_connection, is_postgres_store_enabled
from local_rag.logger import log

_STATUS_VALUES = frozenset({"PENDING", "MIGRATING", "VERIFYING", "COMPLETE", "FAILED"})


@dataclass(frozen=True, slots=True)
class VectorBackendConfigRow:
    org_id: str
    backend: str
    status: str
    job_id: str | None
    migrated_at: datetime | None
    error: str | None


def _row_from_record(record: tuple[Any, ...]) -> VectorBackendConfigRow:
    return VectorBackendConfigRow(
        org_id=str(record[0]),
        backend=str(record[1]),
        status=str(record[2]),
        job_id=str(record[3]) if record[3] is not None else None,
        migrated_at=record[4],
        error=str(record[5]) if record[5] is not None else None,
    )


def upsert_vector_backend_config(
    *,
    org_id: str,
    backend: str,
    status: str,
    job_id: str | None = None,
    error: str | None = None,
    migrated_at: datetime | None = None,
) -> None:
    oid = (org_id or "").strip()
    if not oid:
        raise ValueError("org_id is required")
    normalized_status = (status or "").strip().upper()
    if normalized_status not in _STATUS_VALUES:
        raise ValueError(f"invalid status: {status!r}")
    if not is_postgres_store_enabled():
        log.warning("[vector_backend_config] postgres store disabled; skipping persist org_id=%s", oid)
        return
    with get_postgres_connection(bypass_rls=True) as conn:
        conn.execute(
            """
            INSERT INTO vector_backend_config (org_id, backend, status, job_id, migrated_at, error)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (org_id) DO UPDATE SET
                backend = EXCLUDED.backend,
                status = EXCLUDED.status,
                job_id = EXCLUDED.job_id,
                migrated_at = EXCLUDED.migrated_at,
                error = EXCLUDED.error
            """,
            (oid, backend.strip().lower(), normalized_status, job_id, migrated_at, error),
        )
        conn.commit()
    log.info(
        "[vector_backend_config] upsert org_id=%s backend=%s status=%s job_id=%s",
        oid,
        backend,
        normalized_status,
        job_id,
    )


def get_vector_backend_config(org_id: str) -> VectorBackendConfigRow | None:
    oid = (org_id or "").strip()
    if not oid or not is_postgres_store_enabled():
        return None
    with get_postgres_connection(bypass_rls=True) as conn:
        row = conn.execute(
            """
            SELECT org_id, backend, status, job_id, migrated_at, error
            FROM vector_backend_config
            WHERE org_id = %s
            """,
            (oid,),
        ).fetchone()
    if row is None:
        return None
    return _row_from_record(row)


def resolve_org_vector_backend(org_id: str) -> str | None:
    row = get_vector_backend_config(org_id)
    if row is None:
        return None
    if row.status == "COMPLETE":
        return row.backend
    return None
