"""Postgres registry for ingested documents (stable identity across renames)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from local_rag.db.postgres import ensure_schema, get_postgres_connection, is_postgres_store_enabled
from local_rag.logger import log


def _registry_enabled() -> bool:
    if not is_postgres_store_enabled():
        return False
    try:
        import psycopg_pool  # noqa: F401
    except ImportError:
        return False
    return True


@dataclass(frozen=True)
class IngestDocumentRow:
    document_id: str
    org_id: str
    project_id: str
    source_key: str
    doc_hash: str


def _row_from_record(record) -> IngestDocumentRow:
    return IngestDocumentRow(
        document_id=str(record[0]),
        org_id=str(record[1]),
        project_id=str(record[2]),
        source_key=str(record[3]),
        doc_hash=str(record[4]),
    )


def list_active_by_doc_hash(
    org_id: str,
    project_id: str,
    doc_hash: str,
    *,
    exclude_source: str | None = None,
) -> list[IngestDocumentRow]:
    if not _registry_enabled() or not org_id or not project_id or not doc_hash:
        return []
    try:
        conn_ctx = get_postgres_connection(bypass_rls=True)
    except Exception as exc:
        log.debug("ingest document registry lookup skipped: %s", exc)
        return []
    with conn_ctx as conn:
        ensure_schema(conn)
        if exclude_source:
            rows = conn.execute(
                """
                SELECT document_id, org_id, project_id, source_key, doc_hash
                FROM ingest_documents
                WHERE org_id = %s
                  AND project_id = %s
                  AND doc_hash = %s
                  AND deleted_at IS NULL
                  AND source_key <> %s
                ORDER BY source_key
                """,
                (org_id, project_id, doc_hash, exclude_source),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT document_id, org_id, project_id, source_key, doc_hash
                FROM ingest_documents
                WHERE org_id = %s
                  AND project_id = %s
                  AND doc_hash = %s
                  AND deleted_at IS NULL
                ORDER BY source_key
                """,
                (org_id, project_id, doc_hash),
            ).fetchall()
    return [_row_from_record(row) for row in rows]


def register_ingested_document(
    org_id: str,
    project_id: str,
    source_key: str,
    doc_hash: str,
) -> str | None:
    """Upsert active registry row; returns ``document_id`` when postgres is enabled."""
    if not _registry_enabled() or not org_id or not project_id:
        return None
    document_id = str(uuid.uuid4())
    try:
        conn_ctx = get_postgres_connection(bypass_rls=True)
    except Exception as exc:
        log.debug("ingest document registry upsert skipped: %s", exc)
        return None
    with conn_ctx as conn:
        ensure_schema(conn)
        by_hash = conn.execute(
            """
            SELECT document_id
            FROM ingest_documents
            WHERE org_id = %s
              AND project_id = %s
              AND doc_hash = %s
              AND deleted_at IS NULL
            LIMIT 1
            """,
            (org_id, project_id, doc_hash),
        ).fetchone()
        if by_hash is not None:
            document_id = str(by_hash[0])
            conn.execute(
                """
                UPDATE ingest_documents
                SET source_key = %s, ingested_at = %s
                WHERE document_id = %s::uuid
                """,
                (source_key, datetime.now(timezone.utc), document_id),
            )
            conn.commit()
            return document_id
        by_source = conn.execute(
            """
            SELECT document_id
            FROM ingest_documents
            WHERE org_id = %s
              AND project_id = %s
              AND source_key = %s
              AND deleted_at IS NULL
            LIMIT 1
            """,
            (org_id, project_id, source_key),
        ).fetchone()
        if by_source is not None:
            document_id = str(by_source[0])
            conn.execute(
                """
                UPDATE ingest_documents
                SET doc_hash = %s, ingested_at = %s
                WHERE document_id = %s::uuid
                """,
                (doc_hash, datetime.now(timezone.utc), document_id),
            )
            conn.commit()
            return document_id
        conn.execute(
            """
            INSERT INTO ingest_documents (
                document_id, org_id, project_id, source_key, doc_hash
            )
            VALUES (%s::uuid, %s, %s, %s, %s)
            """,
            (document_id, org_id, project_id, source_key, doc_hash),
        )
        conn.commit()
    return document_id


def soft_delete_by_source_keys(
    org_id: str,
    project_id: str,
    source_keys: set[str],
) -> int:
    if not _registry_enabled() or not org_id or not project_id or not source_keys:
        return 0
    keys = sorted(source_keys)
    try:
        conn_ctx = get_postgres_connection(bypass_rls=True)
    except Exception as exc:
        log.debug("ingest document registry delete skipped: %s", exc)
        return 0
    with conn_ctx as conn:
        ensure_schema(conn)
        cur = conn.execute(
            """
            UPDATE ingest_documents
            SET deleted_at = %s
            WHERE org_id = %s
              AND project_id = %s
              AND deleted_at IS NULL
              AND source_key = ANY(%s)
            """,
            (datetime.now(timezone.utc), org_id, project_id, keys),
        )
        conn.commit()
        return int(cur.rowcount)
